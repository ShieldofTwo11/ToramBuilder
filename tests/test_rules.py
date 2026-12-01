import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.rules import skill_point_summary, stat_point_summary, clamp_skill_level


def test_skill_point_accounting():
    result = skill_point_summary(418, {"1": 10, "2": 5})
    assert result == {"available": 418, "spent": 15, "remaining": 403, "over_budget": 0}


def test_over_budget_is_reported_not_blocked():
    result = skill_point_summary(3, {"1": 5})
    assert result["remaining"] == -2
    assert result["over_budget"] == 2


def test_stat_point_accounting():
    result = stat_point_summary(100, {"STR": 40, "DEX": 20})
    assert result["spent"] == 60 and result["remaining"] == 40


def test_skill_level_cap():
    assert clamp_skill_level(12) == 10
    assert clamp_skill_level(-1) == 0
