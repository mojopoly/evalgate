"""Live scorer on Claude. Structured output, so the score is validated before the gate sees it.

Auth: `ant auth login`, or set ANTHROPIC_API_KEY.
"""

import anthropic
from pydantic import BaseModel, Field

from evalgate import Scored

MODEL = "claude-haiku-5-5"
PRICE_PER_MTOK = {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125}

SYSTEM = """You grade LinkedIn posts on how human they read.
Score 1 to 7. 7 reads like one specific person wrote it. 1 reads machine written.
Flag each sentence fragment that reads machine written, copied exactly from the post.
Never flag a concrete number, a named source, or a specific anecdote."""


class Grade(BaseModel):
    score: int = Field(ge=1, le=7)
    flagged_spans: list[str]


class ClaudeScorer:
    def __init__(self, client: anthropic.Anthropic | None = None):
        self.client = client or anthropic.Anthropic()

    def score(self, text: str) -> Scored:
        response = self.client.messages.parse(
            model=MODEL,
            max_tokens=2048,
            output_config={"effort": "low"},
            system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": text}],
            output_format=Grade,
        )
        if response.stop_reason == "refusal" or response.parsed_output is None:
            raise RuntimeError(f"no grade returned, stop_reason={response.stop_reason}")
        grade = response.parsed_output
        spans = [s for s in grade.flagged_spans if s in text]
        return Scored(score=grade.score, flagged_spans=spans, cost_usd=_cost(response.usage))


def _cost(usage) -> float:
    total = (
        usage.input_tokens * PRICE_PER_MTOK["input"]
        + usage.output_tokens * PRICE_PER_MTOK["output"]
        + (usage.cache_read_input_tokens or 0) * PRICE_PER_MTOK["cache_read"]
        + (usage.cache_creation_input_tokens or 0) * PRICE_PER_MTOK["cache_write"]
    )
    return total / 1_000_000
