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
TEMPORARY = {408, 429, 500, 502, 503, 504}
# What Gemini understands of a JSON schema.
_KEYWORDS = frozenset(
    "type description properties required additionalProperties enum format minimum"
    " maximum items prefixItems minItems maxItems anyOf".split()
)


class GeminiFailed(Exception):
    """The message is shown to the user."""


def simple_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The shape of the answer, without what Gemini does not know.

    Our own check of the answer still uses all of the rules. Lengths are told in
    words, because Gemini ignores them in a schema.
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
        if "properties" in node:
            result["properties"] = {
                name: simple(value) for name, value in node["properties"].items()
            }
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
) -> str:
    """The answer as JSON text. It still has to be checked."""
    import httpx  # not needed while the samples are used

    if not key.get_secret_value():
        raise GeminiFailed(
            "Google Gemini is not connected yet. Enter GEMINI_API_KEY in .env."
        )
    today = datetime.now(UTC).date().isoformat()
    question = {
        "model": model,
        "system_instruction": f"{instructions} Write in English. Today is {today}.",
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
    ends, pause = time.monotonic() + seconds, 2.0
    while True:
        left = ends - time.monotonic()
        try:
            response = httpx.post(URL, json=question, headers=headers, timeout=left)
            status = response.status_code
        except httpx.HTTPError:
            status, problem = 503, "Google Gemini could not be reached. Is the internet on?"
        else:
            try:
                body = response.json()
            except ValueError:
                body = {}
            if status == 200:
                return _text_of(body)  # empty when it was cut off or refused
            problem = _explain(status, body if isinstance(body, dict) else {})
        wait = pause + random.random()
        if status not in TEMPORARY or time.monotonic() + wait + 5 > ends:
            raise GeminiFailed(problem)
        time.sleep(wait)
        pause *= 3
