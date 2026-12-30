import pytest

from ai_engine.evaluation import coverage, duplicate_rate, eligibility_accuracy, precision_at_k, recall_at_k
from ai_engine.tests.factories import opp, student


def test_precision_at_k():
    rec = ["a", "b", "c", "d"]
    rel = {"a", "c", "z"}
    assert precision_at_k(rec, rel, 2) == 0.5       # hits: a  -> 1/2
    assert precision_at_k(rec, rel, 3) == pytest.approx(2 / 3)
    assert precision_at_k(rec, rel, 10) == pytest.approx(2 / 10)  # divides by k
    assert precision_at_k(rec, set(), 3) == 0.0


def test_recall_at_k():
    rec = ["a", "b", "c", "d"]
    rel = {"a", "c", "z"}
    assert recall_at_k(rec, rel, 2) == pytest.approx(1 / 3)
    assert recall_at_k(rec, rel, 4) == pytest.approx(2 / 3)
    assert recall_at_k([], rel, 4) == 0.0


def test_accepts_recommendation_dicts():
    recs = [{"opportunity_id": "a"}, {"opportunity_id": "b"}]
    assert precision_at_k(recs, ["a"], 2) == 0.5


def test_none_without_ground_truth():
    assert precision_at_k(["a"], None, 3) is None
    assert recall_at_k(["a"], None, 3) is None
    assert recall_at_k(["a"], [], 3) is None
    assert precision_at_k(["a"], ["a"], 0) is None
    assert coverage([["a"]], None) is None and coverage([["a"]], []) is None
    assert duplicate_rate([]) is None and duplicate_rate(None) is None
    assert eligibility_accuracy(None) is None and eligibility_accuracy([]) is None
    assert eligibility_accuracy([{"predicted": "Eligible"}]) is None  # unlabelled


def test_coverage():
    assert coverage([["a", "b"], ["b", "c"], ["x"]], ["a", "b", "c", "d"]) == 0.75


def test_duplicate_rate():
    assert duplicate_rate(["a", "b", "a", "a"]) == 0.5
    assert duplicate_rate(["a", "b"]) == 0.0
    items = [{"opportunity_id": "1", "title": "X  Y", "provider": "P"},
             {"opportunity_id": "2", "title": "x y", "provider": "p"},
             {"opportunity_id": "3", "title": "Z", "provider": "P"}]
    assert duplicate_rate(items) == pytest.approx(1 / 3)


def test_eligibility_accuracy_with_predictions_and_engine_assessment():
    cases = [
        {"predicted": "Eligible", "expected": "Eligible"},
        {"predicted": "Eligible", "expected": "Not Eligible"},
        {"student": student(cgpa=2.0), "opportunity": opp(min_cgpa=3.0), "expected": "Not Eligible"},
        {"student": student(), "opportunity": opp(min_cgpa=3.0), "expected": "Possibly Eligible"},
        {"predicted": "Eligible"},  # skipped, no label
    ]
    assert eligibility_accuracy(cases) == 0.75
