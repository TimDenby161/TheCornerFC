"""The research queue: ideas for making a model better that have not been tested yet, in the order
to test them (experiments/ideas.json).

The weekly research routine (experiments/RESEARCH.md) takes the first queued ideas, registers each as an experiment in the
model change register (experiments/changes) before running it, and then marks the idea as
registered with that change's id. From then on the change record speaks for it: a test that fails
is ruled out there, one that passes is ranked there by its gain. The routine also adds new ideas
and re-orders the queue, so unlike the register this file is edited.

The tracker (/admin/changes) shows the queue under "Next to test". Nothing here changes a model.
"""
import json
import re
from pathlib import Path

QUEUE = Path(__file__).resolve().parents[2] / "experiments" / "ideas.json"
MODELS = ("club", "player", "lineup", "match", "betting", "fantasy", "national")
STATUSES = ("queued", "registered", "dropped")
TEXT = ("title", "why", "test", "source")
_ID = re.compile(r"^I-[0-9]{3}$")
_MC = re.compile(r"^MC-[0-9]{4}$")
_DAY = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def problems(idea):
    """What is wrong with one idea, as a list of sentences. Empty when it is fine."""
    if not isinstance(idea, dict):
        return ["an idea is an object"]
    out = []
    if not isinstance(idea.get("id"), str) or not _ID.match(idea["id"]):
        out.append("its id is I- and three digits")
    if idea.get("model") not in MODELS:
        out.append(f"its model is one of: {', '.join(MODELS)}")
    for key in TEXT:
        if not isinstance(idea.get(key), str) or not idea[key].strip():
            out.append(f"{key} is missing")
    if not isinstance(idea.get("added"), str) or not _DAY.match(idea["added"]):
        out.append("added is a date (YYYY-MM-DD)")
    status = idea.get("status")
    if status not in STATUSES:
        out.append(f"its status is one of: {', '.join(STATUSES)}")
    change = idea.get("change")
    if status == "registered" and (not isinstance(change, str) or not _MC.match(change)):
        out.append("a registered idea names its change (MC- and four digits)")
    if status != "registered" and change is not None:
        out.append("only a registered idea names a change")
    if status == "dropped" and (not isinstance(idea.get("note"), str) or not idea["note"].strip()):
        out.append("a dropped idea says why in its note")
    if "note" in idea and idea["note"] is not None and not isinstance(idea["note"], str):
        out.append("note is text")
    return out


def load(path=None, known_changes=None):
    """The queue, in order. Raises ValueError naming each idea that is wrong. known_changes: the
    register's ids, to check a registered idea names one that exists."""
    path = Path(path or QUEUE)
    if not path.exists():
        return []
    try:
        ideas = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"The research queue is not JSON ({exc})") from exc
    if not isinstance(ideas, list):
        raise ValueError("The research queue is a list of ideas")
    wrong, seen = [], set()
    for i, idea in enumerate(ideas, 1):
        found = problems(idea)
        if isinstance(idea, dict):
            if idea.get("id") in seen:
                found.append("its id is used twice")
            seen.add(idea.get("id"))
            if known_changes is not None and idea.get("status") == "registered" and idea.get("change") not in known_changes:
                found.append(f"{idea.get('change')} is not in the register")
        wrong += [f"idea {i} ({idea.get('id') if isinstance(idea, dict) else '?'}): {p}" for p in found]
    if wrong:
        raise ValueError("The research queue has problems:\n  " + "\n  ".join(wrong))
    return ideas


def queued(ideas):
    """The ideas still to test, first to test first, numbered from 1."""
    return [{**idea, "rank": n} for n, idea in enumerate((x for x in ideas if x["status"] == "queued"), 1)]
