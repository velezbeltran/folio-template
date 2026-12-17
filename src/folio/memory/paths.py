"""One memory layout per course. Unversioned courses keep their original paths."""
from pathlib import Path

SCHEMA = 2


class CoursePaths:
    def __init__(self, root: Path, schema):
        if type(schema) is not int or schema not in (1, SCHEMA):
            raise ValueError(f"Unsupported course schema {schema}. Check your Folio version.")
        self.root = root
        self.current = schema == SCHEMA

    def directory(self, role):
        if role not in ("shared", "tutor", "editor"):
            raise ValueError("Unknown memory directory.")
        if self.current:
            directory = self.root / "memory" / role
        else:
            directory = self.root / ".folio" if role == "editor" else self.root
        return checked_directory(self.root, directory)

    def create(self):
        for role in ("shared", "tutor", "editor"):
            self.directory(role).mkdir(parents=True, mode=0o700, exist_ok=True)
        (self.directory("shared") / "history.jsonl").touch()

    def check(self):
        for role in ("shared", "tutor", "editor"):
            self.directory(role)
        if self.current:
            if not (self.directory("shared") / "history.jsonl").is_file():
                raise ValueError("Missing memory/shared/history.jsonl. Restore the complete course.")
            if (self.root / "history.jsonl").exists():
                raise ValueError("Ambiguous course history. Keep one memory layout.")
        elif (self.root / "memory/shared/history.jsonl").exists():
            raise ValueError("Check schema_version before opening this course.")


def checked_directory(root, path):
    current = root
    for component in path.relative_to(root).parts:
        current /= component
        if current.is_symlink() or (current.exists() and not current.is_dir()):
            raise ValueError("Use regular directories inside the course.")
    return path
