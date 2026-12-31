"""The only place that talks to an AI. Everything else calls ask().

AI_MODE in .env chooses who answers:
- "mock": free answers from this PC. They are samples and always say so.
- "anthropic": the real AI. It is built in Stage 12, and refused until then.

A task says which kind of answer it needs. So the rest of the app gets the same
shape from every AI, and another one can be added here without other changes.
"""

import os
from collections.abc import Callable
from typing import Any, Generic, NamedTuple, Protocol, TypeVar

from pydantic import BaseModel

from app.config import settings

# LangChain can send everything it does to an outside service. Never allow it,
# whatever the settings of this PC say.
for name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2"):
    os.environ[name] = "false"

Answer = TypeVar("Answer", bound=BaseModel)


class AiUnavailable(Exception):
    """The message is shown to the user."""


class Task(NamedTuple, Generic[Answer]):
    """One kind of question for the AI."""

    name: str
    instructions: str  # what the real AI is told
    answer: type[Answer]
    sample: Callable[[dict[str, Any]], Answer]  # what the mock answers


class Result(NamedTuple, Generic[Answer]):
    answer: Answer
    model: str  # who answered
    is_sample: bool  # True: nothing in it is real


class Provider(Protocol):
    def ask(self, task: Task[Answer], facts: dict[str, Any]) -> Result[Answer]: ...


class MockProvider:
    def ask(self, task: Task[Answer], facts: dict[str, Any]) -> Result[Answer]:
        answer = task.answer.model_validate(task.sample(facts).model_dump())
        return Result(answer, "mock", is_sample=True)


def _provider() -> Provider:
    if settings.ai_mode == "mock":
        return MockProvider()
    raise AiUnavailable("The real AI is not connected yet. Set AI_MODE to mock.")


def ask(task: Task[Answer], facts: dict[str, Any]) -> Result[Answer]:
    """facts is what the AI may know: only data of the company that asks."""
    return _provider().ask(task, facts)
