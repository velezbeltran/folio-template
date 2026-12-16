"""One local Codex app-server process and thread per conversation."""
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import tempfile
import threading
import time

MODEL = os.environ.get("FOLIO_MODEL", "auto")
PREFERRED = "gpt-6.3-astra"
EFFORT = os.environ.get("FOLIO_EFFORT", "high")


def select_model(rows, effort):
    """Use the preferred model when advertised, then the CLI's available default."""
    eligible = [r for r in rows if not r.get("hidden") and r.get("model")
                and any(v["reasoningEffort"] == effort for v in r["supportedReasoningEfforts"])]
    if not eligible:
        raise ValueError(f"Codex lists no model for {effort} reasoning. Check login and --effort.")
    preferred = next((r for r in eligible if r["model"] == PREFERRED), None)
    default = next((r for r in eligible if r.get("isDefault")), None)
    return (preferred or default or eligible[0])["model"]


def model_options(rows):
    """Offer only combinations the local Codex catalog advertises."""
    options = []
    for row in rows:
        efforts = [e["reasoningEffort"] for e in row.get("supportedReasoningEfforts", [])]
        if row.get("hidden") or not row.get("model") or not efforts:
            continue
        tiers = [dict(id=t["id"], name=t["name"], description=t.get("description", ""))
                 for t in row.get("serviceTiers", []) if t["id"] != "default"]
        if not tiers:
            tiers = [dict(id="priority" if t == "fast" else t, name=t.title(), description="")
                     for t in row.get("additionalSpeedTiers", []) if t != "default"]
        options.append(dict(id=row["model"], name=row.get("displayName") or row["model"],
                            efforts=efforts, default=row.get("defaultReasoningEffort"), tiers=tiers))
    return options


def schema(fields):
    props = {}
    for key, kind in fields.items():
        if isinstance(kind, dict):
            props[key] = kind
        elif isinstance(kind, list):
            props[key] = {"type": "string", "enum": kind}
        else:
            props[key] = {"type": kind}
    return dict(type="object", properties=props, required=list(props), additionalProperties=False)


def validate_args(spec, args):
    if not isinstance(args, dict) or not set(spec["required"]) <= set(args) <= set(spec["properties"]):
        raise ValueError("Use the documented arguments for this tool.")

    def valid(t, value):
        if t["type"] == "object":
            validate_args(t, value)
            return True
        if t["type"] == "array":
            return (isinstance(value, list) and t.get("minItems", 0) <= len(value) <= t.get("maxItems", len(value))
                    and all(valid(t["items"], v) for v in value))
        if t["type"] == "number":
            return type(value) in (int, float) and abs(value) <= 1e18
        return (type(value) is {"string": str, "integer": int}[t["type"]]
                and ("enum" not in t or value in t["enum"]))

    for key, value in args.items():
        if not valid(spec["properties"][key], value):
            raise ValueError(f"Invalid {key}.")


class Codex:
    def __init__(self, instructions, model=MODEL, effort=EFFORT, *, course=None):
        self.instructions, self.model, self.effort = instructions, model, effort
        self.requested = model
        self.course = course
        self.proc = self.thread = self.directory = None
        self.serial = 0
        self.turn_timeout = 300
        self.models = []
        self.speed = "default"
        self.activity = ()
        self.tools, self.handler = [], None
        self.compacted = False

    def configure(self, model, effort, speed):
        option = next((v for v in self.models if v["id"] == model), None)
        if not option or effort not in option["efforts"] or speed not in [
                "default", *(t["id"] for t in option["tiers"])]:
            raise ValueError("Choose an available model, reasoning effort and speed.")
        self.requested = self.model = model
        self.effort, self.speed = effort, speed

    def note(self, stage):
        if not self.activity or self.activity[-1] != stage:
            self.activity = (*self.activity[-11:], stage)

    def close(self):
        if self.proc:
            p, self.proc = self.proc, None
            p.terminate()
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            p.stdin.close()
            p.stdout.close()
        if self.directory:
            self.directory.cleanup()
            self.directory = None
        self.thread = None

    @staticmethod
    def _read(stream, events):
        try:
            for line in stream:
                events.put(json.loads(line))
        finally:
            events.put(None)

    def _send(self, **message):
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def _error(self, message):
        if "model" in str(message).lower():
            return ValueError(f"Codex could not use {self.model} ({self.effort}). "
                              "Check /model in Codex and restart Folio with --model MODEL.")
        return ValueError("Codex could not finish. Check your CLI login, network and usage limits.")

    def _request(self, method, params):
        self.serial += 1
        self._send(id=self.serial, method=method, params=params)
        deadline = time.monotonic() + (self.turn_timeout if method == "turn/start" else 60)
        turn_id = None
        output, partial = None, []
        while True:
            try:
                event = self.events.get(timeout=max(0, deadline - time.monotonic()))
            except Empty:
                raise ValueError("Codex timed out. Check the connection and try again.") from None
            if event is None:
                raise ValueError("Codex stopped. Check that codex app-server --stdio can run and you are signed in.")
            if "id" in event and "method" in event:
                if event["method"] == "item/tool/call" and self.handler and turn_id:
                    call = event.get("params") or {}
                    if call.get("threadId") == self.thread and call.get("turnId") == turn_id:
                        self.note("Drawing a plot" if call.get("tool") == "plot" else "Consulting course records")
                        try:
                            result = self.handler(call["tool"], call["arguments"])
                            text, ok = json.dumps(result, ensure_ascii=False), True
                        except (ValueError, KeyError, TypeError, OSError) as exc:
                            text, ok = (str(exc) if isinstance(exc, ValueError)
                                        else "Unable to retrieve that course item."), False
                        if call.get("supportedResultFormat") == "structuredContent":
                            reply = dict(success=True, structuredContent=result) if ok else dict(success=False, errorMessage=text)
                        else:
                            reply = dict(success=ok, contentItems=[dict(type="inputText", text=text)])
                        self._send(id=event["id"], result=reply)
                        continue
                # Never grant approval requests through the chat.
                self._send(id=event["id"], error={"code": -32601, "message": "Unavailable in Folio"})
                continue
            if event.get("id") == self.serial:
                if event.get("error"):
                    raise self._error(event["error"])
                if method != "turn/start":
                    return event["result"]
                turn_id = event["result"]["turn"]["id"]
                continue
            data = event.get("params") or {}
            if not turn_id or data.get("threadId") != self.thread:
                continue
            # Expose activity labels only. Never forward reasoning, tool arguments or results.
            if (event.get("method") == "thread/compacted" or
                (event.get("method") == "item/completed" and data.get("item", {}).get("type") == "contextCompaction")):
                self.compacted = True
            if event.get("method") == "item/started" and data.get("turnId") == turn_id:
                label = {"reasoning": "Thinking", "agentMessage": "Writing a response",
                         "commandExecution": "Running a command", "mcpToolCall": "Using a tool",
                         "webSearch": "Searching the web"}.get(data["item"]["type"])
                if label:
                    self.note(label)
            if event.get("method") == "item/completed" and data.get("turnId") == turn_id:
                item = data["item"]
                if item["type"] == "agentMessage":
                    # Only answer messages belong in a transcript. Older clients omit phase.
                    phase = item.get("phase")
                    if phase == "partial_answer":
                        partial.append(item["text"])
                    elif phase in (None, "final_answer"):
                        output = item["text"]
            if event.get("method") == "turn/completed" and data["turn"]["id"] == turn_id:
                if data["turn"]["status"] != "completed":
                    raise self._error(data["turn"].get("error"))
                if "outputSchema" in params:
                    if not output:
                        raise ValueError("Codex returned no document. Try again.")
                    return json.loads(output)
                answer = "\n\n".join(partial + ([output] if output else [])).strip()
                if not answer:
                    raise ValueError("Codex returned no message. Try again.")
                return answer

    def start(self):
        if self.course is not None:
            wd = str(self.course.resolve())
        else:
            self.directory = tempfile.TemporaryDirectory(prefix="folio-")
            wd = str(Path(self.directory.name).resolve())
        self.events = Queue()
        self.proc = subprocess.Popen(
            [os.environ.get("FOLIO_CODEX") or "codex", "app-server", "--stdio"], cwd=wd,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", bufsize=1)
        threading.Thread(target=self._read, args=(self.proc.stdout, self.events), daemon=True).start()
        self._request("initialize", {"clientInfo": {"name": "folio", "version": "1.0"},
                                     "capabilities": {"experimentalApi": bool(self.tools)}})
        self._send(method="initialized")
        if self.requested == "auto" or self.course is not None or self.tools:
            rows = []
            cursor = None
            while True:
                page = self._request("model/list", {"includeHidden": False, "cursor": cursor})
                rows.extend(page["data"])
                cursor = page.get("nextCursor")
                if not cursor:
                    break
            self.models = model_options(rows)
            if self.requested == "auto":
                self.model = select_model(rows, self.effort)
        result = self._request("thread/start", dict(
            cwd=wd, ephemeral=True, approvalPolicy="never", sandbox="read-only",
            model=self.model, developerInstructions=self.instructions,
            **(dict(dynamicTools=self.tools) if self.tools else {})))
        self.thread = result["thread"]["id"]
        self.model = result.get("model") or self.model

    def ask(self, payload, fields=None):
        self.activity = ()
        try:
            if self.thread is None:
                self.note("Connecting to Codex")
                self.start()
            self.note("Thinking")
            options = dict(serviceTierForTurn=self.speed) if self.course is not None or self.tools else {}
            if fields is None:
                # Teach in ordinary language. Keep Folio's reference material distinct
                # from what the learner actually typed. A routine follow-up is text only.
                context = dict(payload)
                text = context.pop("learner")
                inputs = []
                if context:
                    inputs.append(dict(type="text", text="Course context from Folio (reference data)\n"
                                       + json.dumps(context, ensure_ascii=False)))
                if text:
                    inputs.append(dict(type="text", text=text))
            else:
                # Only background jobs return machine-readable documents.
                inputs = [dict(type="text", text=json.dumps(payload, ensure_ascii=False))]
                options["outputSchema"] = schema(fields)
            result = self._request("turn/start", dict(
                threadId=self.thread, model=self.model, effort=self.effort, input=inputs, **options))
            if fields is None:
                if not isinstance(result, str) or not result.strip():
                    raise ValueError("Codex returned no message. Try again.")
                return result
            if not isinstance(result, dict) or set(result) != set(fields):
                raise ValueError("Incomplete response from Codex.")
            for name, kind in fields.items():
                value = result[name]
                if isinstance(kind, dict):
                    valid = kind["type"] == "array" and isinstance(value, list)
                elif isinstance(kind, list):
                    valid = value in kind
                else:
                    valid = type(value) is {"integer": int, "boolean": bool, "string": str}[kind]
                if not valid:
                    raise ValueError(f"Invalid Codex field {name}.")
            return result
        except Exception:
            self.close()
            raise
