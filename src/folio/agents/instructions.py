"""Shared role guides and per-course Markdown preferences."""
import re

from folio.config import ASSETS

GUIDES = ASSETS / "instructions"
ROLES = {"TUTOR_AGENT", "EDITOR_AGENT", "REFLECTION_AGENT"}
HEADER = re.compile(r"^##[ \t]+([A-Z][A-Z0-9_]*_AGENTS?)[ \t]*$", re.I)


def guide(*names):
    return "\n\n".join((GUIDES / name).read_text(encoding="utf-8").strip() for name in names)


def preferences(text, role):
    """Old, unscoped teaching preferences go to the tutor and reflection only."""
    if role not in ROLES:
        raise ValueError("Unknown runtime agent.")
    enabled = role != "EDITOR_AGENT"
    parts = []
    fence = None
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if fence:
            if stripped.startswith(fence) and not stripped.strip(fence[0]):
                fence = None
        elif match := re.match(r"^(`{3,}|~{3,})", stripped):
            fence = match[1]
        elif match := HEADER.fullmatch(stripped):
            name = match[1].upper()
            if name not in ROLES and name != "ALL_AGENTS":
                raise ValueError(f"Unknown project instruction heading {name}. Use ALL_AGENTS, "
                                 "TUTOR_AGENT, EDITOR_AGENT or REFLECTION_AGENT.")
            enabled = name in ("ALL_AGENTS", role)
            continue
        if enabled:
            parts.append(line)
    return "".join(parts)
