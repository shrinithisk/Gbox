import asyncio
import json
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel

from app.core.config import get_settings

T = TypeVar("T", bound=BaseModel)


class LLMServiceError(Exception):
    """Raised when Gemini API configuration or invocation fails."""


@dataclass(slots=True)
class ToolSpec:
    """Registered tool callable with Gemini JSON schema declaration."""

    name: str
    description: str
    parameters_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(slots=True)
class ToolInvocationRecord:
    tool_name: str
    tool_input: dict[str, Any]
    tool_output: dict[str, Any]


_llm_purpose: ContextVar[str] = ContextVar("llm_purpose", default="default")


@contextmanager
def use_llm_purpose(purpose: str):
    """Route Gemini calls inside this block to a purpose-specific API key."""
    token = _llm_purpose.set(purpose)
    try:
        yield
    finally:
        _llm_purpose.reset(token)


def _get_candidate_keys() -> list[str]:
    settings = get_settings()
    purpose = _llm_purpose.get()
    ordered = (
        [settings.gemini_classify_api_key, settings.gemini_api_key]
        if purpose == "classify"
        else [settings.gemini_api_key, settings.gemini_classify_api_key]
    )
    keys = [
        k.strip()
        for k in ordered
        if k and k.strip() and not k.strip().startswith("REPLACE_WITH")
    ]
    deduped = list(dict.fromkeys(keys))
    if not deduped:
        raise LLMServiceError("GEMINI_API_KEY is not configured in environment variables.")
    return deduped


async def _call_gemini_with_retry(
    *,
    model: str,
    contents: Any,
    config: types.GenerateContentConfig,
    max_attempts: int = 2,
):
    candidate_keys = _get_candidate_keys()
    last_exc: Exception | None = None

    for api_key in candidate_keys:
        client = genai.Client(api_key=api_key)
        delay = 1.0
        for attempt in range(1, max_attempts + 1):
            try:
                return await asyncio.to_thread(
                    client.models.generate_content,
                    model=model,
                    contents=contents,
                    config=config,
                )
            except genai_errors.APIError as exc:
                last_exc = exc
                code = getattr(exc, "code", None)
                if code == 429:
                    # Try next configured key immediately if one is available
                    break
                if code in {500, 502, 503, 504} and attempt < max_attempts:
                    await asyncio.sleep(delay)
                    delay *= 2
                    continue
                raise LLMServiceError(f"Gemini API error ({code}): {exc}") from exc

    code = getattr(last_exc, "code", None)
    raise LLMServiceError(f"Gemini API error ({code}): {last_exc}") from last_exc


async def generate_structured(
    *,
    system_instruction: str,
    prompt: str,
    response_schema: type[T],
) -> T:
    """Invoke Gemini and parse directly into a Pydantic model."""
    settings = get_settings()

    config = types.GenerateContentConfig(
        system_instruction=system_instruction,
        response_mime_type="application/json",
        response_schema=response_schema,
        temperature=0.1,
    )

    response = await _call_gemini_with_retry(
        model=settings.gemini_model,
        contents=prompt,
        config=config,
    )
    if response.parsed is not None and isinstance(response.parsed, response_schema):
        return response.parsed
    if response.text:
        return response_schema.model_validate_json(response.text)
    raise LLMServiceError("Gemini returned an empty structured response.")


async def run_agent_with_tools(
    *,
    system_instruction: str,
    prompt: str,
    tools: list[ToolSpec],
    response_schema: type[T],
    max_tool_rounds: int = 4,
) -> tuple[T, list[ToolInvocationRecord]]:
    """Run a Gemini function-calling loop, then produce a validated Pydantic output."""
    settings = get_settings()

    declarations = [
        types.FunctionDeclaration(
            name=t.name,
            description=t.description,
            parameters_json_schema=t.parameters_schema,
        )
        for t in tools
    ]
    tool_map = {t.name: t for t in tools}

    contents: list[types.Content] = [
        types.Content(role="user", parts=[types.Part.from_text(text=prompt)])
    ]
    invocations: list[ToolInvocationRecord] = []

    if declarations:
        tool_config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=[types.Tool(function_declarations=declarations)],
            temperature=0.1,
        )
        for _ in range(max_tool_rounds):
            resp = await _call_gemini_with_retry(
                model=settings.gemini_model,
                contents=contents,
                config=tool_config,
            )
            if not resp.candidates or not resp.candidates[0].content:
                break

            model_content = resp.candidates[0].content
            contents.append(model_content)

            fn_calls = [
                part.function_call
                for part in (model_content.parts or [])
                if part.function_call is not None
            ]
            if not fn_calls:
                break

            fn_response_parts: list[types.Part] = []
            for call in fn_calls:
                name = call.name or ""
                args = dict(call.args or {})
                spec = tool_map.get(name)
                if spec is None:
                    result_payload = {"error": f"Unknown tool: {name}"}
                else:
                    try:
                        result_payload = await spec.handler(args)
                    except Exception as exc:  # noqa: BLE001
                        result_payload = {"error": str(exc)}

                invocations.append(
                    ToolInvocationRecord(
                        tool_name=name,
                        tool_input=args,
                        tool_output=result_payload,
                    )
                )
                fn_response_parts.append(
                    types.Part.from_function_response(
                        name=name,
                        response=result_payload,
                    )
                )

            contents.append(types.Content(role="user", parts=fn_response_parts))

    # Final structured output step synthesizing gathered tool context
    structured_prompt = (
        f"{prompt}\n\n"
        "Tool observations gathered during reasoning:\n"
        f"{json.dumps([{'tool': i.tool_name, 'input': i.tool_input, 'output': i.tool_output} for i in invocations], default=str)}\n\n"
        "Now produce the final structured JSON matching the required schema."
    )
    parsed = await generate_structured(
        system_instruction=system_instruction,
        prompt=structured_prompt,
        response_schema=response_schema,
    )
    return parsed, invocations
