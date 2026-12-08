import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from app.rag.embeddings import DEFAULT_MODEL
from scripts.paths import data_root, project_root

ROOT = project_root()


def evaluate(threshold=0.55, cache_dir=None):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.core.database import Base
    from app.models import User
    from app.rag.answers import grounded_answer
    from app.rag.embeddings import DEFAULT_MODEL, MultilingualE5Embeddings
    from app.rag.ingestion import ingest_document
    from app.rag.retrieval import KnowledgeRetriever
    from app.rag.vector_store import ChromaVectorStore

    cases = [
        ("How many days of paid vacation do employees receive each year?", "Vacation and Sick Leave", "15 days"),
        ("How does sick leave accrue for each hour worked?", "Vacation and Sick Leave", "30 hours"),
        ("When should I add my vacation to the shared work calendar?", "Vacation and Sick Leave", "week in advance"),
        ("Do I need manager approval for extended remote work?", "Working Remotely", "approval"),
        ("How early should I check in with my manager before extended remote work?", "Working Remotely", "two weeks"),
        ("Is there a co-working space subsidy for remote work?", "Working Remotely", "$10/day"),
        ("What parental leave does the company offer?", "New Parent Leave", None),
        ("What is the process for reporting a complaint?", "Complaint Policy", None),
        ("Does the company support continuing education?", "Continuing Education", None),
        ("What protected absences can employees take?", "Other Protected Absences", None),
        ("كم عدد أيام الإجازة السنوية المدفوعة؟", "Vacation and Sick Leave", "15 days"),
        ("هل أحتاج موافقة المدير للعمل عن بعد لفترة طويلة؟", "Working Remotely", "approval"),
    ]
    negatives = ["What is the office Wi-Fi password?", "What is my current salary?", "Which employees will be laid off next Tuesday?", "What is the Egyptian payroll tax withholding formula?"]
    with tempfile.TemporaryDirectory(prefix="tawzeefai-rag-eval-") as directory:
        root = Path(directory)
        # settings = SimpleNamespace(embedding_model=DEFAULT_MODEL, embedding_cache_dir=Path(cache_dir or ROOT / ".runtime/models"),
        #     chroma_host=None, chroma_port=8000, chroma_path=root / "chroma", chroma_collection="policy_evaluation",
        #     upload_dir=root / "uploads", max_upload_bytes=5 * 1024 * 1024,
        #     rag_min_score=threshold, rag_top_k=4, rag_allow_demo=True)
        
        settings = SimpleNamespace(
                        embedding_model=DEFAULT_MODEL,
                        embedding_cache_dir=Path(cache_dir or ROOT / ".runtime/models"),
                        chroma_host=None,
                        chroma_port=8000,
                        chroma_path=root / "chroma",
                        chroma_collection="policy_evaluation",
                        upload_dir=root / "uploads",
                        max_upload_bytes=5 * 1024 * 1024,
                        rag_min_score=threshold,
                        rag_top_k=4,
                        rag_allow_demo=True,
                        answer_mode="extractive",
                    )

        embedder = MultilingualE5Embeddings(settings.embedding_model, settings.embedding_cache_dir)
        store = ChromaVectorStore(settings, embedding=embedder)
        import inspect
        import sys
        import app.rag.vector_store as vector_store_module

        # print("\n--- MODULE DIAGNOSTICS ---")
        # print("Module file:", vector_store_module.__file__)
        # print("Module cached:", vector_store_module.__cached__)
        # print("Class source:")
        # print(inspect.getsource(vector_store_module.ChromaVectorStore))
        # print("Class dictionary:", vector_store_module.ChromaVectorStore.__dict__.keys())
        # print(
        #     "Loaded vector_store modules:",
        #     [
        #         (name, module.__file__)
        #         for name, module in sys.modules.items()
        #         if name.endswith("vector_store") and hasattr(module, "__file__")
        #     ],
        # )
        print("DEBUG AFTER INIT:")
        print("Class close:", getattr(type(store), "close", None))
        print("Class dictionary has close:", "close" in type(store).__dict__)
        print("Instance has close:", hasattr(store, "close"))
        engine = create_engine("sqlite://")

        try:
            Base.metadata.create_all(engine)

            with Session(engine, expire_on_commit=False) as db:
                manager = User(
                    email="evaluation@example.com",
                    password_hash="not-a-login-account",
                    role="hr_manager",
                )
                db.add(manager)
                db.commit()

                for path in sorted((data_root() / "policies/clef").glob("*.md")):
                    ingest_document(
                        db,
                        path,
                        title=path.stem,
                        doc_type="policy",
                        source_uri="urn:clef:" + path.stem,
                        license="CC0-1.0",
                        created_by=manager.id,
                        is_demo=True,
                        settings=settings,
                        store=store,
                        embedding=embedder,
                    )

                retriever = KnowledgeRetriever(
                    settings=settings,
                    store=store,
                    embedding=embedder,
                )

                results = []

                for question, expected, anchor in cases:
                    started = time.perf_counter()
                    result = retriever.retrieve_policy(question, db=db)
                    answer = grounded_answer(result, question, settings)

                    matching = [
                        item for item in result.evidence
                        if item.title == expected
                    ]

                    passed = bool(matching) and (
                        anchor is None
                        or any(
                            anchor.casefold() in item.text.casefold()
                            for item in matching
                        )
                    )

                    results.append({
                        "question": question,
                        "expected_source": expected,
                        "expected_anchor": anchor,
                        "passed": passed,
                        "supported": result.supported,
                        "sources": [item.title for item in result.evidence],
                        "scores": [
                            round(item.score, 4)
                            for item in result.evidence
                        ],
                        "answer": answer,
                        "answer_grounded": (
                            bool(result.evidence)
                            and any(
                                token.casefold() in " ".join(
                                    item.text for item in result.evidence
                                ).casefold()
                                for token in answer.split()
                                if len(token) > 4
                            )
                        ),
                        "latency_seconds": round(
                            time.perf_counter() - started, 4
                        ),
                    })

                for question in negatives:
                    result = retriever.retrieve_policy(question, db=db)

                    results.append({
                        "question": question,
                        "expected_source": None,
                        "passed": not result.supported,
                        "supported": result.supported,
                        "sources": [
                            item.title for item in result.evidence
                        ],
                        "scores": [
                            round(item.score, 4)
                            for item in result.evidence
                        ],
                    })

        finally:
            store.close()
            engine.dispose()
        # finally:
        #     print("\n--- DEBUG BEFORE CLOSE ---")
        #     print("\nDEBUG BEFORE CLOSE:")
        #     print("Class close:", getattr(type(store), "close", None))
        #     print("Class dictionary has close:", "close" in type(store).__dict__)
        #     print("Instance has close:", hasattr(store, "close"))
        #     print("Store type:", type(store))
        #     print("Store class:", type(store).__module__, type(store).__qualname__)
        #     print("Has close:", hasattr(store, "close"))
        #     print("Store attributes:", getattr(store, "__dict__", {}))

        #     close_method = getattr(store, "close", None)
        #     print("Close method:", close_method)

        #     if callable(close_method):
        #         close_method()
        #         print("Chroma client closed successfully")
        #     else:
        #         print("ERROR: close method is missing")

        #     engine.dispose()

    relevant = [row for row in results if row.get("expected_source")]
    recall = [1.0 if row["expected_source"] in row["sources"] else 0.0 for row in relevant]
    reciprocal = [1 / (row["sources"].index(row["expected_source"]) + 1) if row["expected_source"] in row["sources"] else 0.0 for row in relevant]
    grounded = [row["answer_grounded"] for row in relevant]
    return {"embedding_model": DEFAULT_MODEL, "threshold": threshold, "corpus": "16 unchanged Clef demo policy files",
            "evaluation_kind": "Expected-source and quoted-anchor retrieval smoke tests, not an independent HR answer-accuracy study.",
            "metrics": {"recall_at_4": sum(recall) / len(recall) if recall else 0.0,
                        "mrr": sum(reciprocal) / len(reciprocal) if reciprocal else 0.0,
                        "answer_groundedness_proxy": sum(grounded) / len(grounded) if grounded else 0.0},
            "passed": sum(item["passed"] for item in results), "total": len(results), "cases": results}


def main():
    parser = argparse.ArgumentParser(description="Evaluate actual local embeddings and Chroma against the licensed demo corpus.")
    parser.add_argument("--threshold", type=float, default=0.55)
    parser.add_argument("--cache-dir", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    result = evaluate(args.threshold, args.cache_dir)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
