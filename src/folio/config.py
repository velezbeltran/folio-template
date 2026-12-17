"""Application assets and per-user directories are independent of the working directory."""
import json
import os
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
# Editable installs use the checkout. Wheels carry the same assets in the package.
CHECKOUT = None if (PACKAGE / "frontend").is_dir() else PACKAGE.parents[1]
ASSETS = CHECKOUT or PACKAGE
CONFIG = Path.home() / ".config" / "folio" / "config.json"
DEFAULT_REVIEW_SESSIONS = 10


def directory(key, default):
    value = os.environ.get("FOLIO_" + key.upper())
    if value is None and CONFIG.is_file():
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError(f"Expected an object in {CONFIG}.")
        value = config.get(key)
        if value is not None and (not isinstance(value, str) or not Path(value).expanduser().is_absolute()):
            raise ValueError(f"Use an absolute path or ~/ for {key} in {CONFIG}.")
    return Path(value).expanduser().absolute() if value else default


def courses():
    return directory("courses", Path.home() / "folio-study")


def references():
    default = CHECKOUT / "references" if CHECKOUT else CONFIG.parent / "references"
    return directory("references", default)
