"""Small, dependency-free metric helpers (unit-tested in tests/unit/test_eval_metrics.py)."""

import re
from datetime import date

TIER_ORDER = {"weak": 0, "possible": 1, "strong": 2}


def prf(expected: list[str], predicted: list[str]) -> dict:
    """Precision / recall / F1 for two lists of skill names (case-insensitive)."""
    exp = {s.strip().lower() for s in expected}
    got = {s.strip().lower() for s in predicted}
    tp = len(exp & got)
    precision = tp / len(got) if got else (1.0 if not exp else 0.0)
    recall = tp / len(exp) if exp else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "missing": sorted(exp - got),
        "extra": sorted(got - exp),
    }


def _month_index(value: str, today: date) -> int:
    if value.lower() == "present":
        return today.year * 12 + today.month
    year, month = value.split("-")
    return int(year) * 12 + int(month)


def years_from_periods(periods: list[dict], today: date | None = None) -> float:
    """Total years across [{'start': 'YYYY-MM', 'end': 'YYYY-MM' | 'present'}, ...]."""
    today = today or date.today()
    months = sum(_month_index(p["end"], today) - _month_index(p["start"], today) for p in periods)
    return round(months / 12, 2)


def pairwise_tier_accuracy(items: list[tuple[str, float]]) -> tuple[int, int]:
    """items = [(expected_tier, score)]. For every pair with different tiers, the higher
    tier must have a strictly higher score. Returns (correct_pairs, total_pairs)."""
    correct = total = 0
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            (ti, si), (tj, sj) = items[i], items[j]
            if TIER_ORDER[ti] == TIER_ORDER[tj]:
                continue
            total += 1
            high, low = (si, sj) if TIER_ORDER[ti] > TIER_ORDER[tj] else (sj, si)
            if high > low:
                correct += 1
    return correct, total


def concordance(baseline: dict[str, float], other: dict[str, float]) -> float:
    """Share of candidate pairs (with different baseline scores) that keep the same order.
    1.0 means the ranking did not change."""
    keys = sorted(baseline)
    same = total = 0
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = keys[i], keys[j]
            if baseline[a] == baseline[b]:
                continue
            total += 1
            if (baseline[a] > baseline[b]) == (other[a] > other[b]) and other[a] != other[b]:
                same += 1
    return same / total if total else 1.0


def digits(text: str | None) -> str:
    return re.sub(r"\D", "", text or "")
