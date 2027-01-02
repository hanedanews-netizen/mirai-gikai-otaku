"""Both title search and review use the same facility and action vocabulary."""
import json
from pathlib import Path
import re

_RULES = json.loads((Path(__file__).resolve().parents[1]/"topics"/"labels.json").read_text())
_FACILITY = re.compile(_RULES["facilities"])
_CHANGE = re.compile(_RULES["change"])
_MANAGER = re.compile("指定管理者の指定")


def title_matches(value):
    return bool(_MANAGER.search(value) or (_FACILITY.search(value) and _CHANGE.search(value)))


def passages(value):
    # Distant keywords in an entire newsletter are not evidence of one project.
    for match in re.finditer(r"指定管理者の指定|"+_FACILITY.pattern, value):
        a, b = match.span()
        if match.group() != "指定管理者の指定" and not _CHANGE.search(value, max(0, a-35), b+45):
            continue
        yield match.group(), value[max(0,a-65):b+120]
