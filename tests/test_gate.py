import json
from pathlib import Path

import pytest

from evalgate import Fixture, Gates, Scored, load_fixtures, run
from evalgate.cli import main

EXAMPLE = Path(__file__).parent.parent / "examples" / "post_scoring" / "fixtures"


class Fixed:
    """Returns the same Scored for every input."""

    def __init__(self, scored: Scored):
        self.scored = scored

    def score(self, text: str) -> Scored:
        return self.scored


def fx(**kw) -> Fixture:
    base = {"id": "a", "text": "Revenue rose 12% in Q3."}
    return Fixture.model_validate(base | kw)


def test_fixture_needs_exactly_one_of_label_or_range():
    with pytest.raises(ValueError):
        fx()
    with pytest.raises(ValueError):
        fx(label=5, expected_range=(4, 6))


def test_never_flag_span_must_exist_in_text():
    with pytest.raises(ValueError):
        fx(label=5, never_flag_spans=["not in the text"])


def test_mae_gate_fails_at_the_threshold():
    report = run(Fixed(Scored(score=4)), [fx(label=5)], Gates(mae_max=1.0))
    assert report.mae == 1.0
    assert not report.passed


def test_range_gate():
    assert run(Fixed(Scored(score=3)), [fx(expected_range=(1, 3))], Gates()).passed
    assert not run(Fixed(Scored(score=4)), [fx(expected_range=(1, 3))], Gates()).passed


def test_one_protected_span_hit_fails_the_run():
    fixture = fx(label=5, never_flag_spans=["12% in Q3"])
    report = run(Fixed(Scored(score=5, flagged_spans=["rose 12% in Q3"])), [fixture], Gates())
    assert report.results[0].never_flag_hits == ["12% in Q3"]
    assert not report.passed


def test_cost_gate():
    scorer = Fixed(Scored(score=5, cost_usd=0.05))
    assert not run(scorer, [fx(label=5)], Gates(cost_max_usd=0.03)).passed
    assert run(scorer, [fx(label=5)], Gates()).passed


def test_duplicate_ids_rejected(tmp_path):
    for name in ("x.json", "y.json"):
        (tmp_path / name).write_text(json.dumps({"id": "dup", "text": "t", "label": 1}))
    with pytest.raises(ValueError, match="duplicate"):
        load_fixtures(tmp_path)


def test_example_passes_on_the_stub_scorer(tmp_path):
    out = tmp_path / "report.json"
    code = main([
        "run", str(EXAMPLE),
        "--scorer", "examples.post_scoring.stub:KeywordScorer",
        "--cost-max", "0.03",
        "--json", str(out),
    ])
    assert code == 0
    assert json.loads(out.read_text())["passed"] is True


def test_cli_exit_code_2_on_bad_scorer_spec():
    assert main(["run", str(EXAMPLE), "--scorer", "no_colon_here"]) == 2


def test_claude_scorer_drops_spans_not_in_text_and_prices_usage():
    pytest.importorskip("anthropic")
    from types import SimpleNamespace

    from examples.post_scoring.claude import ClaudeScorer, Grade

    usage = SimpleNamespace(
        input_tokens=1_000_000, output_tokens=0,
        cache_read_input_tokens=0, cache_creation_input_tokens=0,
    )
    response = SimpleNamespace(
        stop_reason="end_turn",
        parsed_output=Grade(score=2, flagged_spans=["delve", "invented span"]),
        usage=usage,
    )
    client = SimpleNamespace(messages=SimpleNamespace(parse=lambda **_: response))
    scored = ClaudeScorer(client=client).score("Let's delve in.")
    assert scored.score == 2
    assert scored.flagged_spans == ["delve"]
    assert scored.cost_usd == pytest.approx(0.10)
