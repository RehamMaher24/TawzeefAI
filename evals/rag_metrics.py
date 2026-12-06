"""Metrics for the policy-chat (RAG) evaluation. Pure Python, unit-tested without any model.

An evidence item has .title, .section, .text, .score (Team 1's Evidence objects).
A retrieval result has .supported and .evidence.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Callable


def rank_of(titles: list[str], expected: str) -> int | None:
    """1-based position of the first evidence item from the expected source, or None."""
    for i, t in enumerate(titles, start=1):
        if t == expected:
            return i
    return None


def grounding_report(answer: str, evidence: list[Any]) -> dict:
    """Check that every block of the answer is copied verbatim from the evidence it cites.

    Answers are blocks "[title — section]\\n<text>" separated by blank lines. Text before the
    first block, or an answer with no recognisable block, counts as stray (ungrounded) text.
    """
    headers: dict[str, list[str]] = {}
    for e in evidence:
        headers.setdefault(f"[{e.title} \u2014 {e.section}]", []).append(e.text)
    if not headers:
        return {"segments": 0, "grounded": 0, "stray_text": bool(answer.strip())}
    pattern = re.compile("^(" + "|".join(re.escape(h) for h in headers) + r")\n", re.M)
    matches = list(pattern.finditer(answer))
    if not matches:
        return {"segments": 0, "grounded": 0, "stray_text": bool(answer.strip())}
    stray = bool(answer[: matches[0].start()].strip())
    grounded = 0
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(answer)
        body = answer[m.end():end].strip()
        if body and any(body in text for text in headers[m.group(1)]):
            grounded += 1
    return {"segments": len(matches), "grounded": grounded, "stray_text": stray}


def is_faithful(report: dict) -> bool:
    return report["segments"] > 0 and report["grounded"] == report["segments"] and not report["stray_text"]


def refusal_is_clean(answer: str, evidence: list[Any]) -> bool:
    """A refusal must not repeat retrieved passages (it would look like a real answer)."""
    for e in evidence:
        snippet = e.text.strip()[:40]
        if len(snippet) >= 20 and snippet in answer:
            return False
    return True


@dataclass
class Row:
    qid: str
    question: str
    expected_source: str | None
    anchor: str | None
    language: str
    supported: bool = False
    sources: list[str] = field(default_factory=list)
    scores: list[float] = field(default_factory=list)
    rank: int | None = None
    top1: bool = False
    anchor_hit: bool | None = None
    precision: float | None = None
    faithful: bool | None = None
    refusal_clean: bool | None = None
    passed: bool = False


def evaluate_questions(questions: list[dict], retrieve: Callable[[str], Any],
                       answer: Callable[[Any, str], str]) -> list[Row]:
    rows = []
    for q in questions:
        result = retrieve(q["question"])
        evidence = list(result.evidence)
        text = answer(result, q["question"])
        row = Row(q["id"], q["question"], q.get("expected_source"), q.get("anchor"), q.get("language", "en"))
        row.supported = bool(result.supported)
        row.sources = [e.title for e in evidence]
        row.scores = [round(float(e.score), 4) for e in evidence]
        if row.expected_source is None:  # out of scope: the right behaviour is to refuse
            row.refusal_clean = refusal_is_clean(text, evidence) if not row.supported else None
            row.passed = (not row.supported) and bool(row.refusal_clean)
        else:
            row.rank = rank_of(row.sources, row.expected_source)
            row.top1 = row.rank == 1
            matching = [e for e in evidence if e.title == row.expected_source]
            if row.anchor:
                row.anchor_hit = any(row.anchor.casefold() in e.text.casefold() for e in matching)
            row.precision = (len(matching) / len(evidence)) if evidence else None
            if row.supported:
                row.faithful = is_faithful(grounding_report(text, evidence))
            row.passed = row.supported and row.rank is not None and row.anchor_hit is not False
        rows.append(row)
    return rows


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def summarize(rows: list[Row]) -> dict:
    answerable = [r for r in rows if r.expected_source is not None]
    out_of_scope = [r for r in rows if r.expected_source is None]
    anchored = [r for r in answerable if r.anchor_hit is not None]
    supported_answerable = [r for r in answerable if r.supported]
    return {
        "questions": len(rows), "answerable": len(answerable), "out_of_scope": len(out_of_scope),
        "pass_answerable": sum(r.passed for r in answerable),
        "source_hit": sum(r.rank is not None for r in answerable),
        "top1": sum(r.top1 for r in answerable),
        "mrr": _mean([1 / r.rank if r.rank else 0.0 for r in answerable]),
        "anchor_hit": sum(bool(r.anchor_hit) for r in anchored), "anchored": len(anchored),
        "mean_evidence_precision": _mean([r.precision for r in answerable if r.precision is not None]),
        "false_refusals": sum(not r.supported for r in answerable),
        "correct_refusals": sum(r.passed for r in out_of_scope),
        "faithful_answers": sum(bool(r.faithful) for r in supported_answerable),
        "supported_answerable": len(supported_answerable),
        "overall_passed": sum(r.passed for r in rows),
    }
