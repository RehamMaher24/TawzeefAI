from types import SimpleNamespace as NS

from evals.rag_metrics import (evaluate_questions, grounding_report, is_faithful, rank_of,
                               refusal_is_clean, summarize)


def ev(title, text, score=0.8, section="s"):
    return NS(title=title, section=section, text=text, score=score)


def test_rank_of():
    assert rank_of(["a", "b"], "b") == 2
    assert rank_of(["a"], "z") is None


def test_grounded_answer_is_faithful():
    e = [ev("Leave", "Employees get 15 days of leave.")]
    answer = "[Leave \u2014 s]\nEmployees get 15 days of leave."
    assert is_faithful(grounding_report(answer, e))


def test_altered_text_is_not_faithful():
    e = [ev("Leave", "Employees get 15 days of leave.")]
    answer = "[Leave \u2014 s]\nEmployees get 30 days of leave."
    assert not is_faithful(grounding_report(answer, e))


def test_stray_text_is_not_faithful():
    e = [ev("Leave", "Employees get 15 days.")]
    answer = "Sure! \n\n[Leave \u2014 s]\nEmployees get 15 days."
    assert not is_faithful(grounding_report(answer, e))


def test_answer_without_blocks_is_not_faithful():
    assert not is_faithful(grounding_report("made up", [ev("Leave", "x text here")]))


def test_refusal_must_not_repeat_policy_text():
    e = [ev("Leave", "Employees get fifteen days of paid leave each year.")]
    assert refusal_is_clean("I can't answer that.", e)
    assert not refusal_is_clean("Employees get fifteen days of paid leave each year.", e)


def _run(questions, results):
    it = iter(results)
    cache = {}
    def retrieve(q):
        cache[q] = next(it)
        return cache[q]
    return evaluate_questions(questions, retrieve, lambda r, q: r.answer)


def test_evaluate_and_summarize():
    questions = [
        {"id": "a", "question": "q1", "expected_source": "Leave", "anchor": "15 days"},
        {"id": "b", "question": "q2", "expected_source": "Leave", "anchor": "15 days"},
        {"id": "c", "question": "q3", "expected_source": None},
        {"id": "d", "question": "q4", "expected_source": None},
    ]
    good = [ev("Leave", "15 days paid")]
    results = [
        NS(supported=True, evidence=good, answer="[Leave \u2014 s]\n15 days paid"),          # pass
        NS(supported=False, evidence=[], answer="refused"),                                 # false refusal
        NS(supported=False, evidence=[], answer="No info."),                                # correct refusal
        NS(supported=True, evidence=[ev("Other", "something else entirely here")], answer="x"),  # wrongly answered
    ]
    rows = _run(questions, results)
    s = summarize(rows)
    assert s["pass_answerable"] == 1 and s["false_refusals"] == 1
    assert s["correct_refusals"] == 1 and s["out_of_scope"] == 2
    assert s["top1"] == 1 and s["mrr"] == 0.5
    assert s["faithful_answers"] == 1 and s["supported_answerable"] == 1


def test_wrong_anchor_fails():
    q = [{"id": "a", "question": "q", "expected_source": "Leave", "anchor": "15 days"}]
    r = [NS(supported=True, evidence=[ev("Leave", "ten days")], answer="[Leave \u2014 s]\nten days")]
    rows = _run(q, r)
    assert rows[0].anchor_hit is False and not rows[0].passed
