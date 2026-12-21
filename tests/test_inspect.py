import json
from pathlib import Path

import pytest
from inspect_ai import eval
from inspect_ai.model import ModelOutput, ModelUsage, get_model

from evalgate import Gates
from evalgate.cli import main
from evalgate.inspect_support import fixtures_dataset, gate_log
from examples.post_scoring.inspect_task import post_scoring

FIXTURES = Path(__file__).parent.parent / "examples" / "post_scoring" / "fixtures"


def _run(tmp_path: Path, grades: dict[str, dict], cost: float | None = None):
    ids = [s.id for s in fixtures_dataset(FIXTURES)]
    outputs = [
        ModelOutput.from_content(model="mockllm/model", content=json.dumps(grades[i])) for i in ids
    ]
    for output in outputs:
        output.usage = ModelUsage(
            input_tokens=100, output_tokens=20, total_tokens=120, total_cost=cost
        )
    model = get_model("mockllm/model", custom_outputs=outputs)
    [log] = eval(post_scoring(), model=model, log_dir=str(tmp_path), display="none", max_samples=1)
    return log


def _perfect():
    out = {}
    for sample in fixtures_dataset(FIXTURES):
        meta = sample.metadata or {}
        value = meta["label"] if meta["label"] is not None else meta["expected_range"][0]
        out[sample.id] = {"score": value, "flagged_spans": []}
    return out


def test_dataset_carries_fixture_expectations():
    samples = {s.id: s for s in fixtures_dataset(FIXTURES)}
    mixed = samples["mixed-01"]
    assert mixed.metadata["expected_range"] == [4, 7]
    assert "from $41k to $26k a month" in mixed.metadata["never_flag_spans"]


def test_log_that_matches_every_fixture_passes(tmp_path):
    report = gate_log(_run(tmp_path, _perfect()), Gates(mae_max=1.0))
    assert report.passed, report.format()
    assert report.mae == 0


def test_flagging_a_protected_span_fails_even_with_perfect_scores(tmp_path):
    grades = _perfect()
    grades["mixed-01"]["flagged_spans"] = ["from $41k to $26k a month"]
    report = gate_log(_run(tmp_path, grades), Gates(mae_max=1.0))
    assert not report.passed
    assert any("mixed-01: flagged protected span" in f for f in report.failures)


def test_out_of_range_and_label_error_fail_through_the_cli(tmp_path):
    grades = _perfect()
    grades["mixed-01"]["score"] = 1
    labelled = next(s.id for s in fixtures_dataset(FIXTURES) if s.metadata["label"] is not None)
    grades[labelled]["score"] = 7 if grades[labelled]["score"] < 4 else 1
    log = _run(tmp_path, grades)
    out = tmp_path / "report.json"
    assert main(["inspect", log.location, "--json", str(out)]) == 1
    report = json.loads(out.read_text())
    assert report["passed"] is False
    assert report["mae"] > 1.0
    assert any(f.startswith("mixed-01: scored 1") for f in report["failures"])


def test_cost_gate_refuses_a_log_without_prices(tmp_path):
    log = _run(tmp_path, _perfect())
    with pytest.raises(ValueError, match="no cost in the log"):
        gate_log(log, Gates(mae_max=1.0, cost_max_usd=0.03))
    assert main(["inspect", log.location, "--cost-max", "0.03"]) == 2


def test_unknown_scorer_name_is_bad_input(tmp_path):
    log = _run(tmp_path, _perfect())
    assert main(["inspect", log.location, "--scorer", "nope"]) == 2


def test_cost_gate_reads_inspect_model_usage(tmp_path):
    cheap = gate_log(_run(tmp_path, _perfect(), cost=0.01), Gates(mae_max=1.0, cost_max_usd=0.03))
    assert cheap.passed, cheap.format()
    assert cheap.mean_cost_usd == pytest.approx(0.01)
    pricey = gate_log(_run(tmp_path, _perfect(), cost=0.05), Gates(mae_max=1.0, cost_max_usd=0.03))
    assert pricey.failures == ["mean cost $0.0500 is over $0.03"]
