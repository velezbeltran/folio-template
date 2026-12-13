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
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
import folio

STUB = r'''#!/usr/bin/env python3
import json, sys, pathlib
args = sys.argv[1:]
assert args[0] == 'exec' and '--ephemeral' in args and args[args.index('--sandbox')+1] == 'read-only'
schema = json.loads(pathlib.Path(args[args.index('--output-schema')+1]).read_text())
context = json.loads(sys.stdin.read().split('Course data and conversation\n')[1])
if 'reply' in schema['required']:
    out = dict(reply='What is $x^2$?', outcome='discussion', task='', evidence='',
               insight='Add an example.', resume='Test a new case.')
else:
    out = dict(summary='Added a sentence.', markdown=context['chapter_text']+'\nA test sentence.\n')
assert set(out) == set(schema['required'])
print(json.dumps(out))
'''


@contextmanager
def start(root, use_pair):
    if use_pair:
        # Send the same HTTP bytes through a connected pair of local sockets.
        server = SimpleNamespace(server_port=53000, serve_forever=lambda: None)
        def capture(address, handler):
            server.handler = handler
            return nullcontext(server)
        output = io.StringIO()
        with patch.object(folio, "ROOT", root), patch.object(folio, "HTTPServer", capture), redirect_stdout(output):
            folio.serve(folio.Course("least-squares"))
        yield output.getvalue().split()[1], server.handler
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

    def request(action=None, domain=origin, expected=200):
        conn = HTTPConnection(host, timeout=15)
        if handler:
            conn.sock, peer = socket.socketpair()
            with_peer = lambda: handler(peer, ("127.0.0.1", 0), None)
            thread = Thread(target=with_peer, daemon=True)
            thread.start()
        try:
            if action:
                body = dict(version=version, action=action, skill="kernel", text="Study $x^2$.")
                conn.request("POST", "/" + token, json.dumps(body),
                             {"Origin": domain, "Content-Type": "application/json"})
            else:
                conn.request("GET", "/" + token)
            response = conn.getresponse()
            data = response.read().decode()
            assert response.status == expected, (response.status, data[:150])
            return json.loads(data) if action else data
        finally:
            conn.close()
            if handler:
                peer.close()
                thread.join(5)

    html = request()
    assert '<script nonce="' in html
    state = json.loads(html.split('const D=')[1].split(';\nconst $=')[0])
    version = state["version"]
    chapter = root / "courses/least-squares/book/02-coefficients.md"
    for action in ("turn", "propose", "discard", "propose", "accept", "reset"):
        request(action, "https://example.org", 403)
        result = request(action)
        assert result["state"]["resume"] == "Test a new case."
        if action == "turn":
            assert all("<msup>" in message for message in result["messages"])
        if action == "propose":
            assert "A test sentence." in result["proposal"]["diff"]
        if action in ("accept", "discard"):
            assert ("A test sentence." in chapter.read_text(encoding="utf-8")) == (action == "accept")
        version = result["version"]
        print("PASS", action)
    with patch.object(folio, "ROOT", root):
        assert folio.Course("least-squares").snapshot()["resume"] == "Test a new case."
    print("PASS reload and origin checks (simulated Codex)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socketpair", action="store_true")
    args = parser.parse_args()
    if os.name != "posix":
        sys.exit("Run this optional test on macOS, Linux or WSL.")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("folio.py", "ui.html", "style.css"):
            shutil.copyfile(SRC / name, root / name)
        shutil.copytree(SRC / "templates/least-squares", root / "templates/least-squares")
        with patch.object(folio, "ROOT", root):
            folio.new_course("least-squares", source="least-squares")
        cli = root / "codex"
        cli.write_text(STUB, encoding="utf-8")
        cli.chmod(0o755)
        with patch.dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"]):
            if shutil.which("codex") != str(cli):
                sys.exit("Could not select the local stub. No model calls attempted.")
            with start(root, args.socketpair) as (url, handler):
                check(root, url, handler)


if __name__ == "__main__":
    main()
