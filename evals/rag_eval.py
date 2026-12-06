"""Evaluate the employee policy chat against a golden question set, at several score thresholds.

Run from the project root with the FULL project dependencies installed (chromadb, fastembed, langchain):
    python -m evals.rag_eval
    python -m evals.rag_eval --thresholds 0.35 0.45 0.55 0.65 0.75 --default-threshold 0.55

It builds the same pipeline as Team 1's scripts/evaluate_rag.py (local embeddings, Chroma, the 16
licensed Clef demo policies). The first run downloads the embedding model (slow).
Writes evals/reports/rag_report.md and rag_report.json.
"""

import argparse
import json
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from evals.rag_metrics import evaluate_questions, summarize

ROOT = Path(__file__).resolve().parent
QUESTIONS = ROOT / "golden" / "policy_questions.json"
REPORTS = ROOT / "reports"
DEFAULT_THRESHOLDS = [0.35, 0.45, 0.55, 0.65, 0.75]


def md_table(headers: list[str], rows: list[list]) -> str:
    esc = lambda v: str(v).replace("|", "\\|").replace("\n", " ")
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(esc(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def build_pipeline(cache_dir: Path | None, workdir: Path):
    """Same setup as scripts/evaluate_rag.py. Imports are inside so this module loads without them."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.core.database import Base
    from app.models import User
    from app.rag.embeddings import DEFAULT_MODEL, MultilingualE5Embeddings
    from app.rag.ingestion import ingest_document
    from app.rag.vector_store import ChromaVectorStore
    from scripts.paths import data_root, project_root

    settings = SimpleNamespace(
        embedding_model=DEFAULT_MODEL, embedding_cache_dir=Path(cache_dir or project_root() / ".runtime/models"),
        chroma_host=None, chroma_port=8000, chroma_path=workdir / "chroma", chroma_collection="policy_evaluation",
        upload_dir=workdir / "uploads", max_upload_bytes=5 * 1024 * 1024,
        rag_min_score=0.0, rag_top_k=4, rag_allow_demo=True,
        answer_mode="extractive", llm_api_key=None, llm_model=None, llm_base_url="", llm_timeout_seconds=15,
    )
    embedder = MultilingualE5Embeddings(settings.embedding_model, settings.embedding_cache_dir)
    store = ChromaVectorStore(settings, embedding=embedder)
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = Session(engine, expire_on_commit=False)
    manager = User(email="evaluation@example.com", password_hash="not-a-login-account", role="hr_manager")
    db.add(manager)
    db.commit()
    documents = sorted((data_root() / "policies/clef").glob("*.md"))
    for path in documents:
        ingest_document(db, path, title=path.stem, doc_type="policy", source_uri="urn:clef:" + path.stem,
                        license="CC0-1.0", created_by=manager.id, is_demo=True,
                        settings=settings, store=store, embedding=embedder)
    return settings, embedder, store, db, engine, DEFAULT_MODEL, len(documents)


def run(thresholds: list[float], cache_dir: Path | None) -> dict:
    from app.rag.answers import grounded_answer
    from app.rag.retrieval import KnowledgeRetriever

    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="tawzeefai-rag-eval-", ignore_cleanup_errors=True) as tmp:
        started = time.perf_counter()
        settings, embedder, store, db, engine, model, n_docs = build_pipeline(cache_dir, Path(tmp))
        setup_seconds = round(time.perf_counter() - started, 1)
        per_threshold = {}
        try:
            for t in thresholds:
                s = SimpleNamespace(**vars(settings))
                s.rag_min_score = t
                retriever = KnowledgeRetriever(settings=s, store=store, embedding=embedder)
                rows = evaluate_questions(
                    questions,
                    retrieve=lambda q, r=retriever: r.retrieve_policy(q, db=db),
                    answer=lambda result, q, st=s: grounded_answer(result, q, st),
                )
                per_threshold[t] = {"summary": summarize(rows), "rows": [vars(r) for r in rows]}
        finally:
            db.close()
            engine.dispose()
    return {"embedding_model": model, "documents": n_docs, "answer_mode": "extractive", "top_k": 4,
            "setup_seconds": setup_seconds, "thresholds": {str(t): v for t, v in per_threshold.items()}}


def to_markdown(r: dict, default_threshold: float) -> str:
    out = ["# RAG evaluation: employee policy chat", "",
           f"Embedding model `{r['embedding_model']}`, {r['documents']} policy documents, top {r['top_k']} results, "
           f"answer mode `{r['answer_mode']}`. Questions: `evals/golden/policy_questions.json`.", ""]
    rows = []
    for t, v in r["thresholds"].items():
        s = v["summary"]
        rows.append([t, f"{s['pass_answerable']}/{s['answerable']}", f"{s['source_hit']}/{s['answerable']}",
                     f"{s['top1']}/{s['answerable']}", s["mrr"], s["mean_evidence_precision"], s["false_refusals"],
                     f"{s['correct_refusals']}/{s['out_of_scope']}", f"{s['faithful_answers']}/{s['supported_answerable']}"])
    out += ["## Effect of the score threshold", "",
            md_table(["Threshold", "Answer pass", "Source hit", "Top-1", "MRR", "Evidence precision",
                      "False refusals", "Correct refusals", "Faithful answers"], rows), "",
            "A higher threshold refuses more: fewer wrong answers to out-of-scope questions, but more refusals of "
            "answerable ones. The project default is 0.55.", ""]
    key = str(default_threshold)
    if key in r["thresholds"]:
        bad = [x for x in r["thresholds"][key]["rows"] if not x["passed"]]
        out += [f"## Questions that failed at threshold {default_threshold}", ""]
        out += [md_table(["Id", "Question", "Expected source", "Supported", "Sources returned", "Scores"],
                         [[x["qid"], x["question"], x["expected_source"] or "(out of scope)", x["supported"],
                           ", ".join(x["sources"]) or "-", x["scores"]] for x in bad]), ""] if bad \
            else ["None. Every question behaved as expected.", ""]
    out += ["## Reading the faithfulness column", "",
            "In extractive mode the answer is the retrieved text itself, so faithful answers are expected by "
            "construction. The check still catches a regression in the answer code (extra or altered text). "
            "It becomes a real test only in LLM mode, which this run does not cover.", "",
            "## Limits", "",
            "- Questions were written against the 16 demo policy files, so results describe this corpus, not a real company's policies.",
            "- Pass means the right policy returned and the expected phrase is in it; it does not judge completeness for a human.",
            "- Scores depend on the embedding model; a different model needs a new threshold sweep.",
            "", f"Generated {datetime.now():%Y-%m-%d %H:%M}."]
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate the policy chat (RAG).")
    parser.add_argument("--thresholds", type=float, nargs="+", default=DEFAULT_THRESHOLDS)
    parser.add_argument("--default-threshold", type=float, default=0.55)
    parser.add_argument("--cache-dir", type=Path)
    args = parser.parse_args()

    result = run(args.thresholds, args.cache_dir)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "rag_report.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    (REPORTS / "rag_report.md").write_text(to_markdown(result, args.default_threshold), encoding="utf-8")
    for t, v in result["thresholds"].items():
        s = v["summary"]
        print(f"threshold {t}: pass {s['pass_answerable']}/{s['answerable']}, correct refusals "
              f"{s['correct_refusals']}/{s['out_of_scope']}, MRR {s['mrr']}, faithful {s['faithful_answers']}/{s['supported_answerable']}")
    print(f"Report written to {REPORTS / 'rag_report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
