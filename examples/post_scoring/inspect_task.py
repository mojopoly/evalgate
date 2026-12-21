"""The post scoring fixtures as an Inspect task. Run it, then gate the log.

    inspect eval examples/post_scoring/inspect_task.py --model anthropic/claude-haiku-5-5
    evalgate inspect logs/<that log>.eval --mae-max 1.0 --cost-max 0.03

The cost gate needs Inspect to price the run, so pass --model-cost-config if your Inspect
version has no built in prices for the model.
"""

import json
from pathlib import Path

from inspect_ai import Task, task
from inspect_ai.model import GenerateConfig, ResponseSchema
from inspect_ai.scorer import Score, Target, mean, scorer
from inspect_ai.solver import TaskState, generate, system_message
from inspect_ai.util import json_schema
from pydantic import BaseModel, Field, ValidationError

from evalgate.inspect_support import FLAGGED_SPANS, fixtures_dataset

FIXTURES = Path(__file__).parent / "fixtures"

SYSTEM = """You grade LinkedIn posts on how human they read.
Score 1 to 7. 7 reads like one specific person wrote it. 1 reads machine written.
Flag each sentence fragment that reads machine written, copied exactly from the post.
Never flag a concrete number, a named source, or a specific anecdote."""


class Grade(BaseModel):
    score: int = Field(ge=1, le=7)
    flagged_spans: list[str]


@scorer(metrics=[mean()])
def grade():
    """Read the model's JSON grade. The value is the 1 to 7 score, flagged spans go in metadata."""

    async def score(state: TaskState, target: Target) -> Score:
        try:
            parsed = Grade.model_validate(json.loads(state.output.completion))
        except (json.JSONDecodeError, ValidationError) as exc:
            raise ValueError(f"model did not return a valid grade: {exc}") from exc
        text = state.input_text
        spans = [s for s in parsed.flagged_spans if s in text]
        return Score(value=parsed.score, answer=str(parsed.score), metadata={FLAGGED_SPANS: spans})

    return score


@task
def post_scoring() -> Task:
    return Task(
        dataset=fixtures_dataset(FIXTURES),
        solver=[system_message(SYSTEM), generate()],
        scorer=grade(),
        config=GenerateConfig(
            response_schema=ResponseSchema(
                name="grade", json_schema=json_schema(Grade), strict=True
            )
        ),
    )
