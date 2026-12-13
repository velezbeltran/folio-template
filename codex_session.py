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


class Codex:
    def __init__(self, instructions, model=MODEL, effort=EFFORT, *, course=None):
        self.instructions, self.model, self.effort = instructions, model, effort
        self.requested = model
        self.course = course
        self.proc = self.thread = self.directory = None
        self.serial = 0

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
        deadline = time.monotonic() + (300 if method == "turn/start" else 60)
        turn_id = None
        output = None
        while True:
            try:
                event = self.events.get(timeout=max(0, deadline - time.monotonic()))
            except Empty:
                raise ValueError("Codex timed out. Check the connection and try again.") from None
            if event is None:
                raise ValueError("Codex stopped. Check that codex app-server --stdio can run and you are signed in.")
            if "id" in event and "method" in event:
                # Built-in read-only tools run inside Codex. No approval escalation via chat.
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
            if event.get("method") == "item/completed" and data.get("turnId") == turn_id:
                item = data["item"]
                if item["type"] == "agentMessage":
                    output = item["text"]
            if event.get("method") == "turn/completed" and data["turn"]["id"] == turn_id:
                if data["turn"]["status"] != "completed":
                    raise self._error(data["turn"].get("error"))
                if not output:
                    raise ValueError("Codex returned no tutor message. Try again.")
                return json.loads(output)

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
        self._request("initialize", {"clientInfo": {"name": "folio", "version": "1.0"}})
        self._send(method="initialized")
        if self.requested == "auto":
            rows = []
            cursor = None
            while True:
                page = self._request("model/list", {"includeHidden": False, "cursor": cursor})
                rows.extend(page["data"])
                cursor = page.get("nextCursor")
                if not cursor:
                    break
            self.model = select_model(rows, self.effort)
        result = self._request("thread/start", dict(
            cwd=wd, ephemeral=True, approvalPolicy="never", sandbox="read-only",
            model=self.model, developerInstructions=self.instructions))
        self.thread = result["thread"]["id"]
        self.model = result.get("model") or self.model

    def ask(self, payload, fields):
        try:
            if self.thread is None:
                self.start()
            result = self._request("turn/start", dict(
                threadId=self.thread, model=self.model, effort=self.effort,
                input=[dict(type="text", text=json.dumps(payload, ensure_ascii=False))],
                outputSchema=schema(fields)))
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
