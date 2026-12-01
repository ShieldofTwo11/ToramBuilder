"""Text cleanup for OCR'd skill descriptions.

The in-game tooltips are read from screenshots, so descriptions carry small artifacts: stray
letters/fragments before sentences and bullet lines ("a Shoot small...", "fa *Power +25",
"ln, Grants...", "C Ma Each time...", "Op len, Grants..."), stray pipes and missing spaces
("Power+150"). clean_description() removes them without touching real sentences:

  - artifacts sit at the start of a sentence or directly before a bullet ("*") / tag ("["),
    and are followed by an uppercase letter;
  - up to two short fragments are removed ("C Ma Each", "Op len, Grants");
  - common capitalized sentence starters (A, An, It, In, On, At, As, Is, If, Of, To, ...) are
    kept when they stand alone - only lowercase look-alike noise ("a Shoot") goes;
  - lowercase words that follow lowercase words ("like a bomb") are never touched.
"""
from __future__ import annotations

import re

_TOKEN2 = r"[A-Za-z0-9]{1,2}[,.)]*[ \t]+"
_TOKEN3 = r"[A-Za-z0-9]{1,3}[,.)]*[ \t]+"
_ARTIFACT = re.compile(rf"(?m)(?:^|(?<=[.!?:\])]))[ \t]*({_TOKEN2})(?:{_TOKEN3})?(?=[A-Z*\[])")
_PIPES = re.compile(r"[|▪●○◆]")
_TIGHT_PLUS = re.compile(r"(?<=[A-Za-z])\+(?=\d)")
_BULLET_SPACE = re.compile(r"(?<=[.!?])\*")
_SPACES = re.compile(r"[ \t]{2,}")
_LEAD_SPACES = re.compile(r"(?m)^[ \t]+")

# Capitalized common sentence starters that may legitimately precede another capitalized word.
_KEEP_CAP = {"A", "An", "It", "In", "On", "At", "As", "Is", "If", "Of", "To",
             "Be", "By", "Or", "So", "No", "Do", "We", "My"}
_WORD = re.compile(r"[A-Za-z0-9]{1,3}")


def _artifact_repl(m: "re.Match[str]") -> str:
    words = _WORD.findall(m.group(0))
    if len(words) == 1 and words[0] in _KEEP_CAP and words[0] in m.group(0):
        return m.group(0)                      # e.g. "It Increases..." - real sentence start
    return " "


def clean_description(text: str) -> str:
    if not text:
        return text or ""
    cleaned = text.replace("\uFFFD", "")
    cleaned = _PIPES.sub(" ", cleaned)
    cleaned = _ARTIFACT.sub(_artifact_repl, cleaned)
    cleaned = _BULLET_SPACE.sub(" *", cleaned)
    cleaned = _TIGHT_PLUS.sub(" +", cleaned)
    cleaned = _SPACES.sub(" ", cleaned)
    cleaned = _LEAD_SPACES.sub("", cleaned)
    return cleaned.strip()
