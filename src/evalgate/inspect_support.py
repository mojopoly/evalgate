"""Use evalgate with Inspect AI: load fixtures as an Inspect dataset, gate an Inspect eval log.

Install with the extra: `uv add "evalgate[inspect]"`.

- `fixtures_dataset(dir)` turns evalgate fixtures into Inspect samples. The label, range and
  protected spans ride along in `Sample.metadata`.
- `gate_log(log)` reads a finished Inspect log and applies the same three gates as `evalgate run`.
  It takes the numeric value of one scorer per sample, the spans that scorer put in
  `Score.metadata["flagged_spans"]`, and the sample's cost from Inspect's model usage.
"""

from pathlib import Path

from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.log import EvalLog, EvalSample, read_eval_log

from evalgate.fixtures import load_fixtures
from evalgate.gate import Gates, Report, Result, _overlaps

FLAGGED_SPANS = "flagged_spans"


def fixtures_dataset(directory: Path | str) -> MemoryDataset:
    """One Inspect sample per fixture, with the fixture's expectations in metadata."""
    directory = Path(directory)
    samples = [
        Sample(
            id=f.id,
            input=f.text,
            target="" if f.label is None else str(f.label),
            metadata={
                "label": f.label,
                "expected_range": None if f.expected_range is None else list(f.expected_range),
                "never_flag_spans": f.never_flag_spans,
            },
        )
        for f in load_fixtures(directory)
    ]
    return MemoryDataset(samples, name=directory.name, location=str(directory))


def _score_value(sample: EvalSample, scorer: str | None) -> tuple[float, list[str]]:
    if not sample.scores:
        raise ValueError(f"{sample.id}: sample has no scores")
    if scorer is None:
        if len(sample.scores) > 1:
            names = ", ".join(sorted(sample.scores))
            raise ValueError(f"log has several scorers ({names}), pick one with --scorer")
        score = next(iter(sample.scores.values()))
    elif scorer in sample.scores:
        score = sample.scores[scorer]
    else:
        raise ValueError(f"{sample.id}: no score named {scorer!r}")
    value = score.value
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{sample.id}: score value {value!r} is not a number")
    flagged = (score.metadata or {}).get(FLAGGED_SPANS, [])
    if not isinstance(flagged, list) or not all(isinstance(s, str) for s in flagged):
        raise ValueError(f"{sample.id}: {FLAGGED_SPANS} must be a list of strings")
    return value, flagged


def _cost(sample: EvalSample) -> float | None:
    costs = [u.total_cost for u in sample.model_usage.values()]
    if not costs or any(c is None for c in costs):
        return None
    return sum(c for c in costs if c is not None)


def gate_log(log: EvalLog | Path | str, gates: Gates, scorer: str | None = None) -> Report:
    """Apply the accuracy, safety and cost gates to a finished Inspect eval log."""
    if not isinstance(log, EvalLog):
        log = read_eval_log(str(log))
    if log.status != "success":
        raise ValueError(f"eval status is {log.status!r}, gate only a finished run")
    if not log.samples:
        raise ValueError("log has no samples")

    report = Report(gates=gates)
    for sample in log.samples:
        value, flagged = _score_value(sample, scorer)
        meta = sample.metadata or {}
        label = meta.get("label")
        expected_range = meta.get("expected_range")
        cost = _cost(sample)
        if cost is None and gates.cost_max_usd is not None:
            raise ValueError(
                f"{sample.id}: no cost in the log, run Inspect with model cost data "
                "(--model-cost-config) or drop --cost-max"
            )
        report.results.append(
            Result(
                fixture_id=str(sample.id),
                score=value,
                label=label,
                expected_range=None if expected_range is None else tuple(expected_range),
                never_flag_hits=_overlaps(meta.get("never_flag_spans", []), flagged),
                cost_usd=cost or 0.0,
            )
        )
    return report
