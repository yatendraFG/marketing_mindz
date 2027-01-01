"""Asks Google Gemini, through its "Interactions" web API. Only ai.py uses this.

The free plan costs nothing, but Google may use what it gets to improve its
products, and people may read it. So it is for test data, never for private facts.

Docs: https://ai.google.dev/gemini-api/docs/structured-output
"""

import json
import random
import time
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, SecretStr

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
REVISION = "2026-05-20"
MAX_TOKENS = 30_000  # with the thinking; a strategy needs about 8,000
SECONDS_IN_TOTAL = 110  # the worker allows 300 for two answers and a search
# Used in turn while the chosen model is busy or at its limit, which the free plan
# often is. Each one has its own limit, such as 5 questions a minute.
QUICK_MODEL = "gemini-3.1-flash-lite"  # for simple tasks
OTHER_MODELS = ("gemini-3.6-flash", "gemini-3.5-flash", "gemini-3.1-flash-lite")
SECONDS_FOR_ONE = 45  # then another model is asked; a strategy takes about 20
TEMPORARY = {408, 429, 500, 502, 503, 504}
# What Gemini understands of a JSON schema.
_KEYWORDS = frozenset(
    "type description properties required additionalProperties enum format minimum"
    " maximum items anyOf".split()
)


class GeminiFailed(Exception):
    """The message is shown to the user."""


def simple_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The shape of the answer, without what Gemini does not know.

    Our own check of the answer still uses all of the rules. Lengths are told in
    words: Gemini ignores those of a text, and refuses a schema with long lists.
    Every part is asked for, so that "nothing" is said and not forgotten.
    """
    whole = model.model_json_schema()
    definitions = whole.get("$defs", {})

    def simple(node: dict[str, Any]) -> dict[str, Any]:
        if "$ref" in node:
            return simple(definitions[node["$ref"].rpartition("/")[2]])
        if "const" in node:
            node = {"type": "string", "enum": [node["const"]]}
        result = {key: value for key, value in node.items() if key in _KEYWORDS}
        if longest := node.get("maxLength"):
            result["description"] = f"At most {longest} characters."
        if most := node.get("maxItems"):
            result["description"] = f"{node.get('minItems', 0)} to {most} items."
        if "properties" in node:
            result["properties"] = {
                name: simple(value) for name, value in node["properties"].items()
            }
            result["required"] = list(result["properties"])
        if "items" in node:
            result["items"] = simple(node["items"])
        if "anyOf" in node:
            result["anyOf"] = [simple(option) for option in node["anyOf"]]
        return result

    return simple(whole)


def _explain(status: int, body: dict[str, Any]) -> str:
    """Never the message of Google, because it may repeat what was sent."""
    code = str((body.get("error") or {}).get("code", "")).lower()
    if status in (401, 403) or "api_key" in code:
        return "Google Gemini does not accept the API key. Check GEMINI_API_KEY in .env."
    if status == 429:
        return (
            "The free limit of Google Gemini is reached. Try again in a few minutes,"
            " or tomorrow when the limit of the day is used up."
        )
    if status == 404:
        return "This Gemini model does not exist. Check GEMINI_MODEL in .env."
    if status in TEMPORARY:
        return "Google Gemini has a problem at the moment. Please try again later."
    return f"Google Gemini refused the question (error {status} {code[:40]})."


def _text_of(body: dict[str, Any]) -> str:
    return "".join(
        part.get("text", "")
        for step in body.get("steps") or []
        if step.get("type") == "model_output"
        for part in step.get("content") or []
        if part.get("type") == "text"
    )


def ask(
    key: SecretStr,
    model: str,
    instructions: str,
    facts: dict[str, Any],
    answer: type[BaseModel],
    seconds: float = SECONDS_IN_TOTAL,
    language: str = "English",
) -> tuple[str, str]:
    """The answer as JSON text, and who wrote it. It still has to be checked."""
    import httpx  # not needed while the samples are used

    if not key.get_secret_value():
        raise GeminiFailed(
            "Google Gemini is not connected yet. Enter GEMINI_API_KEY in .env."
        )
    today = datetime.now(UTC).date().isoformat()
    question = {
        "system_instruction": f"{instructions} Write in {language}. Today is {today}.",
        "input": json.dumps(facts, ensure_ascii=False, default=str),
        "generation_config": {"thinking_level": "low", "max_output_tokens": MAX_TOKENS},
        "response_format": {
            "type": "text",
            "mime_type": "application/json",
            "schema": simple_schema(answer),
        },
        "store": False,
    }
    headers = {"x-goog-api-key": key.get_secret_value(), "Api-Revision": REVISION}
    ends, pause = time.monotonic() + seconds, 5.0
    models = list(dict.fromkeys((model, *OTHER_MODELS)))
    tries = 0
    while True:
        model = models[tries % len(models)]
        tries += 1
        left = min(max(ends - time.monotonic(), 1), SECONDS_FOR_ONE, seconds / 2)
        try:
            response = httpx.post(
                URL, json={"model": model} | question, headers=headers, timeout=left
            )
            status = response.status_code
        except httpx.ReadTimeout:
            status, problem = 504, _explain(504, {})
        except httpx.HTTPError:
            status, problem = 503, "Google Gemini could not be reached. Is the internet on?"
        else:
            try:
                body = response.json()
            except ValueError:
                body = {}
            if status == 200:
                return _text_of(body), model  # no text when it was cut off or refused
            problem = _explain(status, body if isinstance(body, dict) else {})
        # A pause only after every model was asked.
        wait = 0 if tries % len(models) else pause + random.random()
        if status not in TEMPORARY or time.monotonic() + wait + 5 > ends:
            raise GeminiFailed(problem)
        if wait:
            time.sleep(wait)
            pause *= 2
