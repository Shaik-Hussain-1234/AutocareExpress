import pytest
from scripts.evaluate_screening import evaluate


def test_paired_alerts():
    rows = [dict(case_id="a",urgent="1",baseline="AMBER",combined="RED",latency_ms=230),
            dict(case_id="b",urgent="0",baseline="AMBER",combined="RED",latency_ms=100),
            dict(case_id="c",urgent="1",baseline="UNKNOWN",combined="UNKNOWN",latency_ms=500)]
    report = evaluate(rows)
    assert report["alerts"]["combined"]["recall"] == .5
    assert report["alerts"]["baseline"]["precision"] is None
    assert report["paired_complete"]["combined_only"] == 1
    assert report["paired_complete"]["baseline_only"] == 1
    assert report["p95_ms"] == 500
    with pytest.raises(ValueError):
        evaluate(rows+rows)
