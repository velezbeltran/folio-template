"""Course-local Git snapshots and recoverable publication. No Git working tree or remote."""
import hashlib
import json
import os
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path

from folio._util import require
from folio.memory.conversations import fcntl
from folio.memory.paths import checked_directory
from folio.textbook import compilation as book

NOTES = ("BOOK_PLAN.md", "EDITORIAL_NOTES.md", "BOOK_INBOX.md")


def local(path):
    require(not path.is_symlink(), "Keep editorial files inside the course.")
    return path.read_bytes() if path.exists() else None


def notes(course):
    folder = course.storage.directory("editor")
    return {name: (local(folder / name) or b"").decode() for name in NOTES}


def encoded(data):
    return json.dumps(data, ensure_ascii=False).encode()


def fingerprint(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


class History:
    """Only a fixed manifest, chapter sources and the three notes enter Git."""
    def __init__(self, root):
        self.folder = root / ".folio"
        self.repo = self.folder / "editions.git"
        self.blobs = {}
        self.recent = None

    def git(self, *args, data=b""):
        require(not self.folder.is_symlink() and not self.repo.is_symlink(),
                "Use a regular private history directory.")
        env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_AUTHOR_NAME="Folio", GIT_AUTHOR_EMAIL="folio@localhost",
                   GIT_COMMITTER_NAME="Folio", GIT_COMMITTER_EMAIL="folio@localhost")
        command = ["git", "--git-dir="+str(self.repo.resolve()), "-c", "core.hooksPath="+os.devnull,
                   "-c", "gc.auto=0", "-c", "core.fsync=committed", *args]
        try:
            return subprocess.run(command, input=data, capture_output=True, check=True,
                                  env=env, timeout=40).stdout
        except FileNotFoundError:
            raise ValueError("Install Git to enable private textbook history.") from None
        except subprocess.SubprocessError as exc:
            detail = getattr(exc, "stderr", None) or b"Git timed out."
            raise ValueError("Private book history failed. " + detail.decode(errors="replace")[:220]) from None

    def versions(self, limit=20, offset=0):
        if not self.repo.exists():
            return []
        if not offset and self.recent is not None and limit == 20:
            return self.recent
        rows = []
        for line in self.git("log", "--all", "--format=%H%x09%at%x09%s", "-n", str(limit),
                             "--skip="+str(offset)).decode().splitlines():
            ref, stamp, subject = line.split("\t", 2)
            rows.append(dict(id=ref, date=int(stamp), summary=subject))
        if not offset and limit == 20:
            self.recent = rows
        return rows

    def save(self, sources, memo, summary):
        if not self.repo.exists():
            self.folder.mkdir(mode=0o700, exist_ok=True)
            self.git("init", "--bare", "--quiet", "--template=", "--initial-branch=editions")
        require(all(re.fullmatch(book.ID, k) for k in sources), "Invalid chapter ID.")
        files = {"order.json":encoded(list(sources))}
        files.update({k+".tex":v.encode() for k, v in sources.items()})
        files.update({name:memo.get(name, "").encode() for name in NOTES})
        tree = []
        for name, data in files.items():
            key = fingerprint(data)
            if key not in self.blobs:
                self.blobs[key] = self.git("hash-object", "-w", "--stdin", data=data).strip().decode()
            tree.append(f"100644 blob {self.blobs[key]}\t{name}\n")
        tree_id = self.git("mktree", data="".join(tree).encode()).strip().decode()
        previous = self.git("for-each-ref", "--format=%(objectname)", "refs/heads/editions").strip().decode()
        parent = ["-p", previous] if previous else []
        title = " ".join(summary.split())[:480] or "Manuscript"
        ref = self.git("commit-tree", tree_id, *parent, data=title.encode()).decode().strip()
        self.git("update-ref", "refs/heads/editions", ref, previous)
        self.recent = None
        # Pack revisions periodically. A maintenance error must never invalidate a saved draft.
        try:
            if int(self.git("rev-list", "--count", ref)) % 64 == 0:
                self.git("repack", "-ad")
        except ValueError:
            pass
        return ref

    def load(self, ref):
        require(isinstance(ref, str) and re.fullmatch("[a-f0-9]{40,64}", ref), "Invalid edition ID.")
        entries = self.git("ls-tree", ref).decode().splitlines()
        names = {line.split("\t")[1]:line.split()[2] for line in entries}
        raw = self.git("cat-file", "--batch", data="".join(v+"\n" for v in names.values()).encode())
        result, start = {}, 0
        for name, oid in names.items():
            end = raw.index(b"\n", start)
            digest, kind, size = raw[start:end].split()
            require(kind == b"blob" and digest.decode() == oid, "Check private Git history.")
            start = end + int(size) + 2
            data = raw[end+1:start-1]
            result[name] = data.decode()
            self.blobs[fingerprint(data)] = oid
        order = json.loads(result["order.json"])
        require(all(re.fullmatch(book.ID,k) for k in order), "Invalid chapter in edition.")
        return {k:result[k+".tex"] for k in order}, {k:result[k] for k in NOTES}

    def import_book(self, course, memo):
        """Import only the verifiable, contiguous portion of an older revision chain."""
        current = course.sources.copy()
        chain = []
        legacy = self.folder / "revisions"
        if not self.repo.exists() and legacy.is_dir() and not legacy.is_symlink():
            for path in sorted(legacy.glob("*.json"), key=lambda p:p.lstat().st_mtime_ns, reverse=True):
                try:
                    row = json.loads(local(path))
                    if row["after"] != book.digest(course.meta, course.notation, current):
                        break
                    prior = dict(current, **{row["key"]:row["before"]})
                    book.index(prior)
                    chain.append((current, row["summary"]))
                    current = prior
                except (KeyError, ValueError, TypeError, OSError):
                    break
        head = self.save(current, memo, "Original manuscript" if chain else "Current manuscript")
        before = None
        for sources, summary in reversed(chain):
            before, head = head, self.save(sources, memo, "Imported · "+summary)
        return head, before


@contextmanager
def locked(root):
    folder = root / ".folio"
    require(not folder.is_symlink(), "Use a regular .folio folder.")
    folder.mkdir(mode=0o700, exist_ok=True)
    with os.fdopen(os.open(folder / "publication.lock", os.O_CREAT | os.O_RDWR |
                           getattr(os, "O_NOFOLLOW", 0), 0o600), "w") as lock:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def target(root, name):
    path = Path(name)
    allowed = {".folio/"+n for n in (*NOTES, "editor.json")}
    allowed.update("memory/editor/"+n for n in NOTES)
    require(name in allowed or (path.parent == Path("book") and path.suffix == ".tex"),
            "Unexpected file in publication journal.")
    dest = root / name
    checked_directory(root, dest.parent)
    require(not dest.is_symlink(), "Use regular book files.")
    return dest


def restore(path, data):
    if data is None:
        path.unlink(missing_ok=True)
    else:
        book.atomic(path, data)


def rollback(root):
    folder = root / ".folio"
    log = folder / "publish.json"
    if not log.exists():
        return
    txn = json.loads(local(log))
    pairs = [(target(root, name), row["before"].encode() if row["before"] is not None else None,
              row["after"]) for name, row in txn["files"].items()]
    if txn.get("writes_pdf",True):
        old = local(folder / "previous.pdf") if txn["previous"] else None
        require(fingerprint(old) == txn["previous"], "The PDF recovery copy has changed.")
        pairs.append((root / "book.pdf", old, txn["pdf"]))
    for path, before, after in pairs:
        require(fingerprint(local(path)) in (fingerprint(before), after),
                f"Recovery paused. {path.name} was edited outside Folio. Preserve your copy first.")
    for path, before, _ in pairs:
        if local(path) != before:
            restore(path, before)
    log.unlink()
    (folder / "previous.pdf").unlink(missing_ok=True)


def recover(root):
    folder = root / ".folio"
    if (folder / "publish.json").exists():
        with locked(root):
            rollback(root)


def publish(course, sources, memo, state, pdf):
    """Caller holds publication lock. Roll back any interrupted multi-file update on startup."""
    root = course.root
    folder = root / ".folio"
    paths = course.paths.copy()
    if list(sources) != list(paths):
        width = max(2, len(str(len(sources))))
        paths = {k:root / "book" / f"{i:0{width}d}-{k}.tex" for i,k in enumerate(sources, 1)}
    files = {p:None for p in course.paths.values() if p not in paths.values()}
    files.update({p:sources[k].encode() for k,p in paths.items()
                  if course.paths.get(k) != p or course.sources.get(k) != sources[k]})
    notes_folder = course.storage.directory("editor")
    files.update({notes_folder / k:v.encode() for k,v in memo.items() if k in NOTES})
    files[folder / "editor.json"] = state
    for path in files:
        target(root, str(path.relative_to(root)))
    files = {p:data for p,data in files.items() if local(p) != data}
    previous = local(root / "book.pdf") if pdf is not None else None
    recovery = folder / "previous.pdf"
    if previous is not None:
        book.atomic(recovery, previous)
    txn = {}
    for p,data in files.items():
        old = local(p)
        txn[str(p.relative_to(root))] = dict(before=old.decode() if old is not None else None,
                                             after=fingerprint(data))
    log = folder / "publish.json"
    book.atomic(log, encoded(dict(files=txn, previous=fingerprint(previous), pdf=fingerprint(pdf),
                                  writes_pdf=pdf is not None)))
    try:
        for path,data in files.items():
            restore(path, data)
        if pdf is not None:
            book.atomic(root / "book.pdf", pdf)
        log.unlink()
    except BaseException:
        rollback(root)
        raise
    course.paths = paths
    course.sources = sources.copy()
    course.titles = book.index(sources)
    try:
        recovery.unlink(missing_ok=True)
    except OSError:
        pass
