"""The only place that talks to an AI. Everything else calls ask().

AI_MODE in .env chooses who answers:
- "mock": free answers from this PC. They are samples and always say so.
- "gemini": Google Gemini on its free plan, for tests with data that is not private.
- "anthropic": the paid AI. It is not built yet, and refused until then.

A task says which kind of answer it needs. So the rest of the app gets the same
shape from every AI, and another one can be added here without other changes.
"""

import os
from collections.abc import Callable
from typing import Any, Generic, NamedTuple, Protocol, TypeVar

from pydantic import BaseModel

from app import gemini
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
    is_simple: bool = False  # a small, quick model can do it
    is_public: bool = False  # for customers: in the language of the company


class Result(NamedTuple, Generic[Answer]):
    answer: Answer
    model: str  # who answered
    is_sample: bool  # True: nothing in it is real


class Provider(Protocol):
    def ask(
        self, task: Task[Answer], facts: dict[str, Any], seconds: float
    ) -> Result[Answer]: ...


class MockProvider:
    def ask(
        self, task: Task[Answer], facts: dict[str, Any], seconds: float
    ) -> Result[Answer]:
        answer = task.answer.model_validate(task.sample(facts).model_dump())
        return Result(answer, "mock", is_sample=True)


class GeminiProvider:
    def ask(
        self, task: Task[Answer], facts: dict[str, Any], seconds: float
    ) -> Result[Answer]:
        key, model = settings.gemini_api_key, settings.gemini_model
        if task.is_simple:
            model = gemini.QUICK_MODEL
        language = (task.is_public and facts.get("language")) or "English"
        try:
            text, model = gemini.ask(
                key, model, task.instructions, facts, task.answer, seconds, language
            )
        except gemini.GeminiFailed as error:
            raise AiUnavailable(str(error)) from None
        # Raises ValidationError when it has the wrong shape or was cut off.
        return Result(task.answer.model_validate_json(text), model, is_sample=False)


def _provider() -> Provider:
    if settings.ai_mode == "mock":
        return MockProvider()
    if settings.ai_mode == "gemini":
        return GeminiProvider()
    raise AiUnavailable("This AI is not connected yet. Set AI_MODE to mock or gemini.")


def ask(
    task: Task[Answer],
    facts: dict[str, Any],
    seconds: float = gemini.SECONDS_IN_TOTAL,
) -> Result[Answer]:
    """facts is what the AI may know: only data of the company that asks."""
    return _provider().ask(task, facts, seconds)
