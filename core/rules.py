from __future__ import annotations

MAX_SKILL_LEVEL = 10
SP_COST_PER_SKILL_LEVEL = 1
STAT_NAMES = ("STR", "INT", "VIT", "AGI", "DEX", "CRT")


def skill_points_spent(skill_levels: dict[str, int]) -> int:
    return sum(max(0, int(level)) for level in skill_levels.values()) * SP_COST_PER_SKILL_LEVEL


def skill_point_summary(available: int, skill_levels: dict[str, int]) -> dict[str, int]:
    spent = skill_points_spent(skill_levels)
    return {"available": max(0, int(available)), "spent": spent,
            "remaining": int(available) - spent, "over_budget": max(0, spent - int(available))}


def stat_point_summary(available: int, allocations: dict[str, int]) -> dict[str, int]:
    spent = sum(max(0, int(v)) for v in allocations.values())
    return {"available": max(0, int(available)), "spent": spent,
            "remaining": int(available) - spent, "over_budget": max(0, spent - int(available))}


def clamp_skill_level(level: int) -> int:
    return min(MAX_SKILL_LEVEL, max(0, int(level)))
