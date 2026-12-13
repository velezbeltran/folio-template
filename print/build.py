"""Build a local PDF from the native LaTeX chapters."""
import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import textbook

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("course")
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--template", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(textbook.ID, args.course):
        parser.error("Invalid course name.")
    folder = ROOT / "courses" / args.course
    if args.template or not folder.exists():
        folder = ROOT / "templates" / args.course
    try:
        print(textbook.export(folder, args.output or ROOT / "dist" / (args.course + ".pdf")))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
