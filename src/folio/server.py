"""Serve one course to a local browser."""
import json
import re
import secrets
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer as HTTPServer

from ._util import encode, require
from .rendering import page, reader_html
from .session import Session


def serve(course, open_browser=False, review_book=False, resume_review=False, **options):
    session = Session(course, **options)
    if review_book and not course.meta.get("planning") and not (
            session.editor.pending or session.editor.offer or session.editor.failure):
        session.editor.schedule(session.focus, manual=True, mode="review")
    # Resume an initial recommendation without requesting another review.
    show_book = review_book or (resume_review and session.editor.offer and len(session.editor.messages) == 2)
    token = secrets.token_urlsafe()
    # Allow the PDF and activity indicator to load during a long Codex turn.
    turns = threading.Lock()
    render_slots = threading.BoundedSemaphore(2)
    can_render = bool(shutil.which("pdftotext") and shutil.which("pdftoppm"))
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def reply(self,body,status=200,typ="application/json"):
            pdf = typ == "application/pdf"
            binary = pdf or typ == "image/png"
            if not binary:
                body = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", typ if binary else typ + "; charset=utf-8")
            if pdf:
                self.send_header("Content-Disposition", 'inline; filename="' + course.root.name + '.pdf"')
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            policy = ("frame-ancestors 'self'" if pdf else
                      "default-src 'none'; script-src 'nonce-"+token+"'; style-src 'unsafe-inline'; "
                      "font-src data:; connect-src 'self'; frame-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            if typ == "text/html" and self.path.partition("?")[0].endswith("/read"):
                policy = ("default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; "
                          "script-src 'nonce-"+token+"'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
            self.send_header("Content-Security-Policy", policy)
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host") != host:
                return self.reply("{}", 404)
            route = self.path.partition("?")[0]
            page_route = re.fullmatch(rf"/{token}/(book|draft)\.pdf/(read|page-([1-9][0-9]{{0,4}})\.png)", route)
            if page_route and can_render:
                try:
                    preview = page_route[1] == "draft"
                    with session.editor.lock:
                        pdf = session.editor.pdf(preview)
                        changed = session.editor.pending["display"]["pages"] if preview else session.editor.pages
                    if page_route[2] == "read":
                        return self.reply(reader_html(pdf, token, changed), 200, "text/html")
                    number = page_route[3]
                    with render_slots:
                        png = subprocess.run(["pdftoppm", "-png", "-scale-to", "1800", "-singlefile",
                                              "-f", number, "-l", number, "-"], input=pdf,
                                             stdout=subprocess.PIPE, timeout=20, check=True).stdout
                    require(png.startswith(b"\x89PNG"), "Page unavailable")
                    return self.reply(png, 200, "image/png")
                except (OSError, ValueError, subprocess.SubprocessError):
                    return self.reply("Page unavailable. Use Open PDF to view the file.", 422, "text/plain")
            if route in (f"/{token}/book.pdf", f"/{token}/draft.pdf"):
                try:
                    return self.reply(session.editor.pdf(route.endswith("/draft.pdf")), 200, "application/pdf")
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    return self.reply(str(exc), 422, "text/plain")
            if route != "/" + token:
                return self.reply("{}", 404)
            with turns:
                doc = page(dict(session.view(), renderPages=can_render))
            self.reply(doc.replace("<script>",'<script nonce="'+token+'">',1),200,"text/html")

        def do_POST(self):
            if (self.headers.get("Origin") != "http://"+host or self.headers.get("Host") != host
                or self.path != "/"+token or self.headers.get("Content-Type")!="application/json"):
                return self.reply("{}",403)
            try:
                n = int(self.headers["Content-Length"])
                require(0<n<=48000,"Invalid request size")
                data = json.loads(self.rfile.read(n))
                if data.get("action") == "activity":
                    response = dict(activity=session.tutor.activity)
                else:
                    with turns:
                        response = session.run(data)
            except Exception as exc:
                message = str(exc) if isinstance(exc,ValueError) else "Could not finish. Check Codex and Pandoc, then retry."
                return self.reply(encode({"error":message}),400)
            self.reply(encode(response))
    with HTTPServer(("127.0.0.1",0),Handler) as srv:
        host = "127.0.0.1:"+str(srv.server_port)
        print("Open http://"+host+"/"+token+" in one tab. Stop with Ctrl+C.",flush=True)
        if open_browser:
            import webbrowser
            webbrowser.open("http://" + host + "/" + token + ("#book" if show_book else ""))
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            with turns:
                session.tutor.close()
            if session.editor.worker:
                session.editor.worker.join()
            session.editor.close()
            if session.memory.worker:
                session.memory.worker.join()
