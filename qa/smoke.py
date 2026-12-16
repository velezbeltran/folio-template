"""Exercise the HTTP handler and a local stub CLI with a disposable course.

Run directly for a loopback test, or use --socketpair without opening a port.
"""
import argparse
from contextlib import contextmanager, nullcontext, redirect_stdout
from http.client import HTTPConnection
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
import folio

@contextmanager
def start(root, use_pair):
    if use_pair:
        # Send the same HTTP bytes through a connected pair of local sockets.
        server = SimpleNamespace(server_port=53000, serve_forever=lambda: None)
        def capture(address, handler):
            server.handler = handler
            return nullcontext(server)
        output = io.StringIO()
        with patch.object(folio, "ROOT", root), patch.object(folio, "HTTPServer", capture):
            session = folio.Session(folio.Course("least-squares"), model="auto", effort="high")
            with patch.object(folio, "Session", return_value=session), redirect_stdout(output):
                folio.serve(session.c)
            try:
                yield output.getvalue().split()[1], server.handler
            finally:
                session.tutor.close()
                session.editor.close()
        return

    proc = subprocess.Popen([sys.executable, "folio.py", "study"], cwd=root,
                            stdout=subprocess.PIPE, text=True)
    try:
        url = next((line.split()[1] for line in proc.stdout if line.startswith("Open http://")), None)
        if not url:
            sys.exit("Could not start the loopback server. Try --socketpair to test without a port.")
        yield url, None
    finally:
        proc.terminate()
        proc.wait()


def check(root, url, handler):
    origin, token = url.rsplit("/", 1)
    host = origin.removeprefix("http://")

    def request(action=None, domain=origin, expected=200, suffix=""):
        conn = HTTPConnection(host, timeout=15)
        if handler:
            conn.sock, peer = socket.socketpair()
            with_peer = lambda: handler(peer, ("127.0.0.1", 0), None)
            thread = Thread(target=with_peer, daemon=True)
            thread.start()
        try:
            if action:
                body = dict(version=version, revision=revision, action=action, skill="kernel", text="Study $x^2$.")
                conn.request("POST", "/" + token, json.dumps(body),
                             {"Origin": domain, "Content-Type": "application/json"})
            else:
                conn.request("GET", "/" + token + suffix)
            response = conn.getresponse()
            data = response.read()
            assert response.status == expected, (response.status, data[:150])
            return data if suffix else json.loads(data) if action else data.decode()
        finally:
            conn.close()
            if handler:
                peer.close()
                thread.join(5)

    html = request()
    assert '<script nonce="' in html
    state, _ = json.JSONDecoder().raw_decode(html.split('const D=', 1)[1])
    version, revision = state["version"], state["book"]["revision"]
    chapter = root / "courses/least-squares/book/02-coefficients.tex"
    initial = chapter.read_bytes()
    for action in ("start", "instructions", "turn", "turn", "goals", "propose", "editor-chat",
                   "preview-plan", "discard", "propose", "apply-plan", "approve-book", "undo", "reset"):
        request(action, "https://example.org", 403)
        result = request(action)
        version = result["version"]
        if action == "instructions":
            assert result["project_instructions"] == "Study $x^2$."
            assert not (chapter.parents[1] / "history.jsonl").read_bytes()
            print("PASS project preferences")
            continue
        info = result["book"]
        assert result["model"] == "gpt-6.3-astra"
        if action == "start":
            assert result["speed"] == "default" and result["models"]
            assert request("activity")["activity"][-2:] == ["Running a command", "Writing a response"]
            assert "never display this string" not in json.dumps(result)
            assert "Where would you like to begin?" in result["messages"][-1][1]
            assert '<figure class="plot">' in result["messages"][-1][1]
            assert not (chapter.parents[1] / "history.jsonl").read_bytes()
        else:
            assert result["state"]["resume"] == "Test a new case."
        if action == "turn":
            assert result["memory"]["updates"][0]["note"] == "Reviewed a square."
            assert all("<msup>" in msg[1] for msg in result["messages"][-2:])
            if len(result["messages"]) == 5:
                assert result["messages"][-1][2][0]["action"] == "revise"
                assert result["state"]["stats"]["normal"]["level"] == 3
                assert "<msup>" in result["state"]["stats"]["normal"]["notes_html"]
        if action == "goals":
            assert result["messages"][-1][2][0]["after"] == "Compare two fits"
            assert result["state"]["stats"]["contrast"]["level"] == 0
        if action in ("propose","editor-chat","preview-plan","apply-plan"):
            deadline = time.monotonic()+60
            while info["busy"] and time.monotonic() < deadline:
                time.sleep(0.15)
                info = request("status")["book"]
            assert not info["busy"] and not info["retry"],info
        if action in ("propose","editor-chat"):
            assert info["offer"] and not info["proposal"] and chapter.read_bytes()==initial
        if action=="preview-plan":
            assert info["proposal"] and "An added observation." in info["proposal"]["diff"], info
            assert request(suffix="/draft.pdf").startswith(b"%PDF")
            if state["renderPages"]:
                assert info["proposal"]["pages"], "Draft should mark the added text"
                draft_view = request(suffix="/draft.pdf/read?v=preview")
                assert b"page-1.png" in draft_view and b"Changes</option>" in draft_view
                assert request(suffix="/draft.pdf/page-1.png").startswith(b"\x89PNG")
        if action in ("apply-plan", "discard", "undo"):
            assert (chapter.read_bytes() != initial) == (action == "apply-plan")
            if action=="apply-plan":
                assert "coefficients" in info["unreviewed"]
        if action == "approve-book":
            assert not info["unreviewed"] and not info["pages"]
            assert request(suffix="/book.pdf?v=updated").startswith(b"%PDF")
            if state["renderPages"]:
                assert b"<option selected>" in request(suffix="/book.pdf/read?v=updated")
                assert request(suffix="/book.pdf/page-2.png").startswith(b"\x89PNG")
                request(suffix="/book.pdf/page-0.png", expected=404)
        revision = info["revision"]
        print("PASS", action)
    # Reflect without changing scores, then check the searchable history.
    info = request("status")["memory"]
    deadline = time.monotonic()+15
    while info["busy"] and time.monotonic()<deadline:
        time.sleep(.05)
        info = request("status")["memory"]
    assert info["plan"] == "Try another example.", info
    assert request("history")["matches"]
    print("PASS reflection and searchable transcripts")
    with patch.object(folio, "ROOT", root):
        state = folio.Course("least-squares").snapshot()
        assert len(state["updates"]) == 3 and state["mastery"]["total"] == 5
        assert state["resume"] == "Test a new case."
    print("PASS reload and origin checks (simulated Codex)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socketpair", action="store_true")
    args = parser.parse_args()
    if os.name != "posix":
        sys.exit("Run this optional test on macOS, Linux or WSL.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("folio.py", "ui.html", "reader.html", "style.css", "app.js", "math.js", "plots.py", "TUTOR.md", "BOOK_GUIDE.md", "textbook.py", "codex_session.py", "mastery.py", "goals.py", "editor.py", "editorial.py", "EDITOR.md", "editions.py", "book_tools.py", "learning.py", "tutor_tools.py", "skill_memory.py"):
            shutil.copyfile(SRC / name, root / name)
        shutil.copytree(SRC / "vendor", root / "vendor")
        shutil.copytree(SRC / "print", root / "print")
        shutil.copytree(SRC / "templates/least-squares", root / "templates/least-squares")
        with patch.object(folio, "ROOT", root):
            folio.new_course("least-squares", source="least-squares")
        cli = root / "codex"
        shutil.copyfile(SRC / "qa/fake_codex.py", cli)
        cli.chmod(0o755)
        with patch.dict(os.environ, FOLIO_MODEL="auto", FOLIO_CODEX=str(cli), FOLIO_EFFORT="high", PATH=str(root) + os.pathsep + os.environ["PATH"]):
            if shutil.which("codex") != str(cli):
                sys.exit("Could not select the local stub. No model calls attempted.")
            with start(root, args.socketpair) as (url, handler):
                check(root, url, handler)


if __name__ == "__main__":
    main()
