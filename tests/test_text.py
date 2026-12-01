import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.text import clean_description

CASES = [
    ("a Shoot small magic arrows.", "Shoot small magic arrows."),
    ("Grants the following effect(s) for Staff. fa *Power +25", "Grants the following effect(s) for Staff. *Power +25"),
    ("(main). Op len, Grants the following effect(s).", "(main). Grants the following effect(s)."),
    ("for Staff. C Ma Each time an attack hits, Casting speed will increase.",
     "for Staff. Each time an attack hits, Casting speed will increase."),
    ("power. a Chance to inflict a status ailment. 6 The status ailment depends.",
     "power. Chance to inflict a status ailment. The status ailment depends."),
    ("like a bomb. It Increases MATK.", "like a bomb. It Increases MATK."),
    ("An Arcane technique. In Toram Online.", "An Arcane technique. In Toram Online."),
    ("lo) Grants effects. C Na | Each time an attack skill hits.", "Grants effects. Each time an attack skill hits."),
    ("*Power+150", "*Power +150"),
    ("Destabilizes the magic lamp's power to use it like a bomb. It's an AoE attack.",
     "Destabilizes the magic lamp's power to use it like a bomb. It's an AoE attack."),
]


def test_clean_description_removes_ocr_artifacts():
    for src, want in CASES:
        assert clean_description(src) == want, f"{src!r} -> {clean_description(src)!r} (want {want!r})"
