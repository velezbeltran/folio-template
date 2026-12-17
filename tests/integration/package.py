"""Build from the sdist, verify the archives and exercise the wheel in isolation."""
import os
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def check_paths(paths):
    for name in paths:
        path = Path(name)
        assert not set(path.parts) & {".folio", ".git", "courses", "conversations", "__pycache__"}, name
        assert path.name not in {"history.jsonl", "PROJECT_INSTRUCTIONS.md", "dump.md", "prior.json"}, name
        assert "references" not in path.parts or path.name == "README.md", name
        assert path.suffix.lower() != ".pdf", name


def main():
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        env = dict(os.environ, FOLIO_COURSES=str(work/"study"), FOLIO_REFERENCES=str(work/"library"))
        env.pop("PYTHONPATH", None)
        subprocess.run(["uv", "build", "--out-dir", tmp], check=True, env=env)
        wheel, = work.glob("*.whl")
        source, = work.glob("*.tar.gz")
        with tarfile.open(source) as archive:
            check_paths(archive.getnames())
        with ZipFile(wheel) as archive:
            check_paths(archive.namelist())
            for directory in ("frontend", "instructions", "templates", "examples"):
                for path in Path(directory).rglob("*"):
                    if path.is_file() and not path.name.startswith("."):
                        assert archive.read("folio/" + path.as_posix()) == path.read_bytes(), path

        def run(*args):
            subprocess.run(args, cwd=work, env=env, check=True)

        run("uv", "venv", "--python", sys.executable, "venv")
        bin_dir = work / "venv/bin"
        python = bin_dir / "python"
        folio = bin_dir / "folio"
        run("uv", "pip", "install", "--python", python, wheel)
        run(folio, "new", "practice", "--from", "spanish")
        run(folio, "check", "practice")
        run(folio, "demo")
        run(python, Path(__file__).with_name("smoke.py").resolve(), "--socketpair")
        print("PASS installed wheel and distribution contents")


if __name__ == "__main__":
    main()
