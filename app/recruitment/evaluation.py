"""Repeatable ranking and retrieval quality metrics used by local evaluations."""

from __future__ import annotations

from typing import Any


def ranking_metrics(rankings: list[list[str]], expected_order: list[str]) -> dict[str, float]:
    if not rankings:
        return {"pairwise_consistency": 1.0, "mean_reciprocal_rank": 0.0}
    pairs = [(a, b) for i, a in enumerate(expected_order) for b in expected_order[i + 1 :]]
    consistent = 0
    reciprocal = 0.0
    for ranking in rankings:
        positions = {value: i for i, value in enumerate(ranking)}
        consistent += sum(positions.get(a, 10**6) < positions.get(b, 10**6) for a, b in pairs)
        reciprocal += 1 / (positions[expected_order[0]] + 1) if expected_order and expected_order[0] in positions else 0
    total = len(rankings) * len(pairs)
    return {"pairwise_consistency": consistent / total if total else 1.0,
            "mean_reciprocal_rank": reciprocal / len(rankings)}


def rag_metrics(rows: list[dict[str, Any]], k: int = 5) -> dict[str, float]:
    recall = []
    reciprocal = []
    for row in rows:
        expected = set(row.get("expected_sources", []))
        retrieved = row.get("retrieved_sources", [])[:k]
        recall.append(len(expected.intersection(retrieved)) / len(expected) if expected else 1.0)
        rank = next((index + 1 for index, source in enumerate(retrieved) if source in expected), None)
        reciprocal.append(1 / rank if rank else 0.0)
    return {f"recall_at_{k}": sum(recall) / len(recall) if recall else 0.0,
            "mrr": sum(reciprocal) / len(reciprocal) if reciprocal else 0.0}
