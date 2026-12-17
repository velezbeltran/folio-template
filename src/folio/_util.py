"""Small validation and serialization helpers."""
import json


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return path.read_text(encoding="utf-8")


def encode(obj):
    return json.dumps(obj, ensure_ascii=False)
