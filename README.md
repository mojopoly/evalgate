# evalgate

A CI gate for LLM features. Fixtures in, pass or fail out.

No prompt change, model swap or effort tweak ships unless it clears three gates:

| Gate | Fails when |
|---|---|
| Accuracy | mean absolute error on hand labelled fixtures reaches `--mae-max`, or a ranged fixture scores outside its range |
| Safety | the model flags any span you marked `never_flag`. One hit fails the run |
| Cost | mean cost per call goes over `--cost-max` |

Extracted from the scoring service behind a production writing grader, where the gate is MAE under 1.0, zero protected span hits and under $0.03 a check.

## Why the never flag gate exists

Graders that flag text drift toward flagging everything that looks suspicious. The expensive mistake isn't a score off by one. It's the model marking a real number, a sourced quote or a specific anecdote as filler, and a user deleting the best line in their post. `never_flag_spans` pins those lines. Any overlap fails the build, regardless of how good the MAE looks.

## Install

```
uv add "evalgate @ git+https://github.com/mojopoly/evalgate"
uv add "evalgate[claude] @ git+https://github.com/mojopoly/evalgate"   # with the Claude example deps
```

## Write a scorer

One method. Return the score, the spans you flagged and what the call cost.

```python
from evalgate import Scored


class MyScorer:
    def score(self, text: str) -> Scored:
        ...
        return Scored(score=5, flagged_spans=["..."], cost_usd=0.0012)
```

[`examples/post_scoring/claude.py`](examples/post_scoring/claude.py) is a full one on Claude Haiku 5.5: structured output validated by Pydantic, a cached system prompt, refusal handling, and cost computed from the usage block.

## Write fixtures

One JSON file per case. A case carries a hand `label` or an `expected_range`, never both.

```json
{
  "id": "mixed-01",
  "text": "We cut cloud spend from $41k to $26k a month by deleting three staging environments nobody used. Seamless? No. Two engineers lost a day each.",
  "expected_range": [4, 7],
  "never_flag_spans": ["from $41k to $26k a month"],
  "notes": "Uses a tell ironically, the numbers must survive"
}
```

Use labels for cases a human scored by hand. Use ranges for synthetic or borrowed cases where only the band is certain. Files starting with `_` are skipped, duplicate ids are rejected, and a `never_flag` span that isn't in the text fails at load time.

## Run it

```
evalgate run examples/post_scoring/fixtures \
  --scorer examples.post_scoring.stub:KeywordScorer \
  --mae-max 1.0 --cost-max 0.03 --json report.json
```

Exit code 0 passes, 1 fails, 2 means bad input. A failing run reads like this:

```
fixtures: 7
MAE on 3 labelled: 2.67 (max 1.0)
ranged in range: 2/4
never flag hits: 1
mean cost: $0.0410 (max $0.03)
result: FAIL
  MAE 2.67 is not under 1.0
  machine-01: scored 4, expected [1, 2]
  machine-02: scored 4, expected [1, 3]
  mixed-01: flagged protected span(s) ['from $41k to $26k a month']
  mean cost $0.0410 is over $0.03
```

## With Inspect AI

Already running evals in [Inspect](https://inspect.aisi.org.uk)? Keep your task, gate its log.

```
uv add "evalgate[inspect] @ git+https://github.com/mojopoly/evalgate"
```

`fixtures_dataset()` loads the same fixture files as an Inspect dataset. Each sample carries its `label`, `expected_range` and `never_flag_spans` in metadata, and the label doubles as the target.

```python
from inspect_ai import Task, task
from evalgate.inspect_support import fixtures_dataset

@task
def post_scoring():
    return Task(dataset=fixtures_dataset("fixtures"), solver=..., scorer=...)
```

Your scorer returns the numeric score as `Score.value` and puts the spans it flagged in `Score.metadata["flagged_spans"]`. Then gate the finished log:

```
inspect eval examples/post_scoring/inspect_task.py --model anthropic/claude-haiku-5-5
evalgate inspect logs/<log>.eval --mae-max 1.0 --cost-max 0.03
```

Cost comes from Inspect's own model usage, so the cost gate needs a priced run. If Inspect has no price for your model, pass `--model-cost-config`, or leave out `--cost-max`. A log with several scorers needs `--scorer NAME`. A log whose eval errored or was cancelled is rejected with exit code 2, since a partial run can't pass a gate.

[`examples/post_scoring/inspect_task.py`](examples/post_scoring/inspect_task.py) is the full task: structured output on a Pydantic schema, spans filtered to text that's really in the post, and a mean metric for the Inspect viewer.

## In CI

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs lint, the unit tests and the example gate on every push using the free offline scorer. Point a second job at your live scorer on pull requests that touch prompts, with the API key in repo secrets.

## License

MIT. Built by [Cyrus Eslamian](https://www.linkedin.com/in/cyruseslamian/).
