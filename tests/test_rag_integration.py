import os

import pytest

from scripts.evaluate_rag import evaluate


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("RUN_RAG_INTEGRATION") != "1", reason="Set RUN_RAG_INTEGRATION=1 to download/use the real multilingual model.")
def test_real_multilingual_policy_retrieval_and_abstention():
    result = evaluate(threshold=0.55)
    failures = [case for case in result["cases"] if not case["passed"]]
    assert not failures, failures
    assert result["passed"] == result["total"] == 16
