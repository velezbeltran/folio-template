"""Course-local transcript storage, search and locking."""
import json
import os
import re
import secrets
import threading
from contextlib import contextmanager
from datetime import datetime

try:
    import fcntl
except ImportError:
    fcntl = None

from folio._util import require
from folio.textbook.compilation import atomic


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def new_id():
    return datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(5)


def read(path):
    require(not path.is_symlink(), "Use regular files for course memory.")
    return path.read_text(encoding="utf-8") if path.exists() else ""


class ConversationLog:
    def __init__(self, course):
        self.c = course
        self.meta = course.root / ".folio" / "reflection.json"
        self.lock = threading.RLock()
        self.begin()

    @property
    def folder(self):
        return self.c.storage.directory("shared") / "conversations"

    def begin(self):
        self.session = new_id()
        self.number = 0

    @contextmanager
    def edit(self):
        # Serialize commits from different Folio windows as well as worker threads.
        with self.lock:
            require(not self.meta.parent.is_symlink(), "Use a regular course folder.")
            self.meta.parent.mkdir(exist_ok=True)
            path = self.meta.parent / "memory.lock"
            with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600), "w") as f:
                if fcntl is not None:
                    fcntl.flock(f, fcntl.LOCK_EX)
                yield

    def state(self):
        return json.loads(read(self.meta) or "{}")

    def path(self, key):
        require(isinstance(key, str) and re.fullmatch(r"[a-z0-9-]{1,72}", key)
                and not self.folder.is_symlink(), "Invalid conversation.")
        path = self.folder / (key + ".jsonl")
        require(not path.is_symlink(), "Use regular conversations.")
        return path

    def store(self, learner, tutor, kind, skill="", ref="", *, plots=None):
        with self.edit():
            if not self.state().get("save", True):
                return
            path = self.path(self.session)
            self.folder.mkdir(exist_ok=True, mode=0o700)
            self.number += 1
            row = dict(at=stamp(), ref=ref or new_id(), kind=kind, skill=skill,
                       learner=learner, tutor=tutor)
            if plots:
                row["plots"] = plots
            with os.fdopen(os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY |
                                   getattr(os, "O_NOFOLLOW", 0), 0o600), "ab") as f:
                f.write((json.dumps(row, ensure_ascii=False) + "\n").encode())
                f.flush()
                os.fsync(f.fileno())

    def rows(self, key):
        return [json.loads(line) for line in read(self.path(key)).splitlines() if line]

    def exchange_tail(self, event):
        try:
            for row in reversed(self.rows(event["transcript"])):
                if row["ref"] == event["ref"]:
                    return dict(ref=row["ref"], learner=row["learner"][-600:], tutor=row["tutor"][-1000:])
        except (ValueError, OSError, KeyError):
            pass
        return None

    def keys(self):
        require(not self.folder.is_symlink(), "Invalid conversations directory.")
        return sorted((p.stem for p in self.folder.glob("*.jsonl") if not p.is_symlink()
                       and re.fullmatch(r"[a-z0-9-]{1,72}", p.stem)), reverse=True)

    def search(self, query="", limit=30, ref=""):
        require(isinstance(query, str) and len(query) <= 200, "Use a short search phrase.")
        require(isinstance(ref,str) and len(ref) <= 200, "Invalid exchange reference.")
        term = query.strip().casefold()
        hits = []
        for key in self.keys():
            rows = self.rows(key)
            for row in reversed(rows):
                if ref and row["ref"] != ref:
                    continue
                for field in ("learner", "tutor"):
                    body = row[field]
                    pos = body.casefold().find(term)
                    if body and pos >= 0:
                        hits.append(dict(id=key, at=row["at"], ref=row["ref"], role=field,
                                         skill=row.get("skill",""), count=len(rows),
                                         excerpt=body[max(0,pos-100):pos+320]))
                        break
                else:
                    continue
                if len(hits) >= limit:
                    return hits
                if not term:
                    break
        return hits

    def delete(self, key):
        with self.edit():
            self.path(key).unlink()
            # Invalidate in-flight reflection. Never restore deleted turns from a cache.
            atomic(self.meta,json.dumps(dict(self.state(), deleted=secrets.token_hex(8))))
            if key == self.session:
                self.begin()
