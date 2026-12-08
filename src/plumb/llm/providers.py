"""Provider adapters. Each turns (system, prompt, images, schema) into a validated object."""

from __future__ import annotations

import base64
import json
import re
import time
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from ..config import OPENAI_COMPAT_PROVIDERS, Settings
from .core import LLMError, Usage

T = TypeVar("T", bound=BaseModel)

_RETRY_WAITS = (6, 15, 30, 60)

# JSON Schema keywords Gemini's response_json_schema accepts; everything else (default, examples...) is dropped.
_GEMINI_KEYS = {
    "$id", "$defs", "$ref", "$anchor", "type", "format", "title", "description", "enum", "items", "prefixItems",
    "minItems", "maxItems", "minimum", "maximum", "anyOf", "oneOf", "properties", "additionalProperties", "required",
}


def gemini_schema(node):
    """Strip a Pydantic JSON Schema down to what Gemini's structured output understands."""
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k in ("properties", "$defs"):
                out[k] = {name: gemini_schema(sub) for name, sub in v.items()}
            elif k in _GEMINI_KEYS:
                out[k] = gemini_schema(v)
        return out
    if isinstance(node, list):
        return [gemini_schema(x) for x in node]
    return node


def _extract_json(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=0)
    return text[start:]


def _provider_failure(provider: str, status: int | None) -> LLMError:
    if status in (401, 403):
        return LLMError(f"{provider} access was denied (HTTP {status}). Check the configured key and model access.")
    if status == 404:
        return LLMError(f"{provider} could not find the configured model or endpoint (HTTP 404). Check PLUMB_MODEL and the endpoint URL.")
    if status == 429:
        return LLMError(f"{provider} rate limit or quota was reached (HTTP 429). Try again later or check your quota.")
    if status is None:
        return LLMError(f"Could not reach {provider}. Check the connection and configured endpoint.")
    return LLMError(f"{provider} rejected the model request (HTTP {status}). Check the model and provider settings.")


class GeminiProvider:
    """Google Gemini via the google-genai SDK (works on the free AI Studio tier)."""

    def __init__(self, s: Settings):
        from google import genai

        key = s.api_key()
        if not key:
            raise LLMError("No Gemini key found. Create one at https://aistudio.google.com/apikey and set GEMINI_API_KEY in .env")
        self.s = s
        self.client = genai.Client(api_key=key)

    def generate_json(self, *, system, prompt, schema: type[T], images, max_tokens) -> tuple[T, Usage]:
        from google.genai import errors, types

        parts: list = [types.Part.from_bytes(data=img, mime_type="image/png") for img in images]
        parts.append(prompt)
        common = dict(system_instruction=system, response_mime_type="application/json", max_output_tokens=min(max_tokens, 65536))
        temp = self.s.temperature if self.s.temperature is not None else (0.0 if "gemini-2" in self.s.model else None)
        if temp is not None:  # Gemini 3 models are tuned for their default temperature
            common["temperature"] = temp
        cfg = types.GenerateContentConfig(response_json_schema=gemini_schema(schema.model_json_schema()), **common)
        last: Exception | None = None
        for wait in (0,) + _RETRY_WAITS:
            if wait:
                time.sleep(wait)
            try:
                resp = self.client.models.generate_content(model=self.s.model, contents=parts, config=cfg)
            except errors.APIError as e:  # 429 rate limit, 5xx overload
                last = e
                msg = str(e)
                if getattr(e, "code", None) == 400 and "schema" in msg.lower() and cfg.response_json_schema is not None:
                    # Older model versions: let the SDK convert the Pydantic class instead.
                    cfg = types.GenerateContentConfig(response_schema=schema, **common)
                    continue
                if getattr(e, "code", None) == 429 and ("PerDay" in msg or "per day" in msg.lower()):
                    raise LLMError(
                        f"The free daily quota for {self.s.model} is used up. Set PLUMB_MODEL to another model "
                        "(see `plumb models`) or try again after midnight Pacific time."
                    ) from e
                if getattr(e, "code", None) in (429, 500, 502, 503, 504):
                    continue
                raise _provider_failure("Gemini", e.code) from e
            um = resp.usage_metadata
            usage = Usage(
                input_tokens=(um.prompt_token_count or 0) if um else 0,
                output_tokens=((um.candidates_token_count or 0) + (getattr(um, "thoughts_token_count", 0) or 0)) if um else 0,
            )
            parsed = getattr(resp, "parsed", None)
            if isinstance(parsed, schema):
                return parsed, usage
            text = resp.text or ""
            try:
                return schema.model_validate_json(_extract_json(text)), usage
            except ValidationError as e:
                last = e
                continue
        if isinstance(last, errors.APIError):
            raise _provider_failure("Gemini", last.code) from last
        raise LLMError("Gemini did not return a valid structured response after retries.") from last


class AnthropicProvider:
    """Claude via the official Anthropic SDK, using structured outputs."""

    def __init__(self, s: Settings):
        import anthropic

        self.s = s
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=s.api_key())

    def generate_json(self, *, system, prompt, schema: type[T], images, max_tokens) -> tuple[T, Usage]:
        content: list[dict] = [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.standard_b64encode(i).decode()}}
            for i in images
        ]
        content.append({"type": "text", "text": prompt})
        kwargs = dict(
            model=self.s.model,
            max_tokens=min(max_tokens, 16000),
            system=system,
            messages=[{"role": "user", "content": content}],
            output_format=schema,
        )
        try:
            resp = self.client.messages.parse(**kwargs)
        except self.anthropic.APIError as e:
            raise _provider_failure("Anthropic", getattr(e, "status_code", None)) from e
        if resp.stop_reason == "refusal":
            raise LLMError("The model declined this request.")
        u = resp.usage
        usage = Usage(
            input_tokens=(u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0),
            output_tokens=u.output_tokens or 0,
        )
        if resp.parsed_output is None:
            raise LLMError(f"No structured output (stop_reason={resp.stop_reason})")
        return resp.parsed_output, usage


class OpenAICompatProvider:
    """Any OpenAI-compatible endpoint: OpenAI, Groq, Cerebras, Mistral, OpenRouter, a local Ollama or vLLM server."""

    def __init__(self, s: Settings):
        import openai

        self.s = s
        self.openai = openai
        self.client = openai.OpenAI(base_url=s.openai_base_url, api_key=s.api_key() or "not-needed")

    def generate_json(self, *, system, prompt, schema: type[T], images, max_tokens) -> tuple[T, Usage]:
        sys = system + "\n\nReturn ONLY one JSON object that validates against this JSON Schema:\n" + json.dumps(schema.model_json_schema())
        user: list[dict] = [{"type": "text", "text": prompt}]
        for img in images:
            user.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(img).decode()}})
        messages = [{"role": "system", "content": sys}, {"role": "user", "content": user if images else prompt}]
        usage = Usage()
        last: Exception | None = None
        for _ in range(3):
            try:
                resp = self.client.chat.completions.create(
                    model=self.s.model, messages=messages, response_format={"type": "json_object"}, temperature=0, max_tokens=max_tokens
                )
            except self.openai.APIError as e:
                raise _provider_failure("OpenAI-compatible endpoint", getattr(e, "status_code", None)) from e
            if resp.usage:
                usage.input_tokens += resp.usage.prompt_tokens or 0
                usage.output_tokens += resp.usage.completion_tokens or 0
            if not resp.choices:
                raise LLMError("The OpenAI-compatible endpoint returned no completion.")
            text = resp.choices[0].message.content or ""
            try:
                return schema.model_validate_json(_extract_json(text)), usage
            except ValidationError as e:
                last = e
                messages = messages + [
                    {"role": "assistant", "content": text},
                    {"role": "user", "content": f"That JSON did not validate: {e}. Return the corrected JSON object only."},
                ]
        raise LLMError("The OpenAI-compatible endpoint did not return a valid structured response after retries.") from last


def make_provider(s: Settings):
    if s.provider == "gemini":
        return GeminiProvider(s)
    if s.provider == "anthropic":
        return AnthropicProvider(s)
    if s.provider in OPENAI_COMPAT_PROVIDERS:
        return OpenAICompatProvider(s)
    raise LLMError(f"Unknown provider '{s.provider}'. Use gemini, anthropic or openai.")
