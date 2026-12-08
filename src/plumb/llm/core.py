"""Model access with caching, throttling and cost metering.

Specialists call `get_llm().json(...)` with a Pydantic schema and get a validated object
back. Every call is cached by content hash, so re-running the same documents is free and
deterministic, and every call is metered (tokens, list-price cost, seconds) so each
specialist can report cost and response time per run.
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import sqlite3
import threading
import time
from concurrent.futures import Future
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Iterator, TypeVar

from pydantic import BaseModel, ValidationError

from ..config import OPENAI_COMPAT_PROVIDERS, Settings, price_for, settings
from ..schemas import RunMeta

T = TypeVar("T", bound=BaseModel)
DEFAULT_MAX_TOKENS = 16000


class LLMError(RuntimeError):
    pass


class OfflineCacheMiss(LLMError):
    pass


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


# --------------------------------------------------------------------------- metering


@dataclass
class Meter:
    tool: str
    calls: int = 0
    cache_hits: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    started: float = field(default_factory=time.perf_counter)
    warnings: list[str] = field(default_factory=list)

    def to_meta(self, s: Settings) -> RunMeta:
        return RunMeta(
            tool=self.tool,
            provider=s.provider,
            model=s.model,
            llm_calls=self.calls,
            cache_hits=self.cache_hits,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            cost_usd=round(self.cost_usd, 5),
            seconds=round(time.perf_counter() - self.started, 2),
            warnings=list(dict.fromkeys(self.warnings)),
        )


_meters: contextvars.ContextVar[tuple[Meter, ...]] = contextvars.ContextVar("plumb_meters", default=())


@contextmanager
def metered(tool: str) -> Iterator[Meter]:
    """Meter every model call made inside the block (nested meters all receive the usage)."""
    m = Meter(tool)
    token = _meters.set(_meters.get() + (m,))
    try:
        yield m
    finally:
        _meters.reset(token)


def warn(message: str) -> None:
    for m in _meters.get():
        m.warnings.append(message)


def run_parallel(fn, items, workers: int = 4) -> list:
    """Map fn over items on a thread pool, keeping the caller's meters (contextvars) in every worker."""
    from concurrent.futures import ThreadPoolExecutor

    items = list(items)
    if len(items) <= 1 or workers <= 1:
        return [fn(x) for x in items]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(contextvars.copy_context().run, fn, x) for x in items]
        return [f.result() for f in futures]


_record_lock = threading.Lock()


def _record(usage: Usage | None, model: str, cached: bool) -> None:
    pin, pout = price_for(model)
    with _record_lock:
        if usage and not cached and not (pin or pout):
            warn(f"No list price is configured for {model}. Cost is unavailable.")
        _record_locked(usage, pin, pout, cached)


def _record_locked(usage: Usage | None, pin: float, pout: float, cached: bool) -> None:
    for m in _meters.get():
        if cached:
            m.cache_hits += 1
            continue
        m.calls += 1
        if usage:
            m.input_tokens += usage.input_tokens
            m.output_tokens += usage.output_tokens
            m.cost_usd += usage.input_tokens / 1e6 * pin + usage.output_tokens / 1e6 * pout


# --------------------------------------------------------------------------- cache


class Cache:
    def __init__(self, path, readonly: bool = False):
        if readonly:
            self._db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._db = sqlite3.connect(path, check_same_thread=False)
            self._db.execute("CREATE TABLE IF NOT EXISTS calls (key TEXT PRIMARY KEY, value TEXT, model TEXT, created REAL)")
        self._lock = threading.Lock()

    def __len__(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]

    def get(self, key: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT value FROM calls WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def put(self, key: str, value: str, model: str) -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO calls VALUES (?,?,?,?)", (key, value, model, time.time()))
            self._db.commit()


# --------------------------------------------------------------------------- client


class LLM:
    def __init__(self, s: Settings | None = None):
        self.s = s or settings()
        local = self.s.cache_dir / "llm.sqlite"
        self.cache = Cache(local, readonly=self.s.offline) if not self.s.offline or local.is_file() else None
        replay = self.s.replay_dir / "llm.sqlite"
        self.replay = Cache(replay, readonly=True) if replay.is_file() else None
        self._provider = None
        self._provider_lock = threading.Lock()
        self._last_call = 0.0
        self._lock = threading.Lock()
        self._requests_lock = threading.Lock()
        self._in_flight: dict[str, Future[str]] = {}
        self.stats = {"calls": 0, "cache_hits": 0}  # running totals, for progress displays

    @property
    def model(self) -> str:
        return self.s.model

    def _get_provider(self):
        with self._provider_lock:
            if self._provider is None:
                from .providers import make_provider

                self._provider = make_provider(self.s)
            return self._provider

    def _throttle(self) -> None:
        gap = 60.0 / max(self.s.rpm, 1)
        with self._lock:
            wait = self._last_call + gap - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()

    def _key(self, *parts: str | bytes) -> str:
        h = hashlib.sha256()
        for p in parts:
            h.update(p if isinstance(p, bytes) else p.encode("utf-8"))
            h.update(b"\x00")
        return h.hexdigest()

    def _cached(self, key: str, schema: type[T]) -> T | None:
        for cache in (self.cache, self.replay):
            if cache is None:
                continue
            hit = cache.get(key)
            if hit is None:
                continue
            try:
                return schema.model_validate_json(hit)
            except ValidationError:
                warn("A recorded model response was invalid and was skipped.")
        return None

    def _record_hit(self) -> None:
        with self._requests_lock:
            self.stats["cache_hits"] += 1
        _record(None, self.s.model, cached=True)

    def json(
        self,
        *,
        system: str,
        prompt: str,
        schema: type[T],
        images: list[bytes] | None = None,
        image_ids: list[str] | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        task: str = "",
    ) -> T:
        """`image_ids` name each image by its source (file hash, page, scale). The cache is keyed on those
        instead of the pixels, so a recorded run replays on machines that render pages slightly differently."""
        images = images or []
        schema_sig = json.dumps(schema.model_json_schema(), sort_keys=True)
        img_key = list(image_ids) if image_ids and len(image_ids) == len(images) else images
        key = self._key("json", self.s.provider, self.s.model, system, prompt, schema_sig, *img_key)
        if self.s.provider in OPENAI_COMPAT_PROVIDERS and self.s.openai_base_url:
            key = self._key(key, "endpoint", self.s.openai_base_url.rstrip("/"))
        if self.s.provider == "gemini" and self.s.temperature is not None:
            key = self._key(key, "temperature", str(self.s.temperature))
        if max_tokens <= 0:
            raise ValueError("The model output token budget must be positive.")
        if max_tokens != DEFAULT_MAX_TOKENS:
            key = self._key(key, "max_tokens", str(max_tokens))

        with self._requests_lock:
            existing = self._in_flight.get(key)
            hit = self._cached(key, schema) if existing is None else None
            pending = Future() if existing is None and hit is None else None
            if pending is not None:
                self._in_flight[key] = pending

        if hit is not None:
            self._record_hit()
            return hit
        if existing is not None:
            obj = schema.model_validate_json(existing.result())
            self._record_hit()
            return obj

        assert pending is not None
        try:
            if not self.s.live_available:
                why = "offline mode is enabled" if self.s.offline else "no API key or local model endpoint is configured"
                raise OfflineCacheMiss(
                    f"No recorded response for '{task or schema.__name__}' and {why}. "
                    "Add a provider key to .env or configure a local model, then check `plumb doctor`. "
                    "To replay a recording, use the matching provider, model and input files."
                )
            provider = self._get_provider()
            self._throttle()
            obj, usage = provider.generate_json(system=system, prompt=prompt, schema=schema, images=images, max_tokens=max_tokens)
            _record(usage, self.s.model, cached=False)
            with self._requests_lock:
                self.stats["calls"] += 1
            serialized = obj.model_dump_json()
            if self.cache is not None:
                try:
                    self.cache.put(key, serialized, self.s.model)
                except (OSError, sqlite3.Error):
                    warn("The model response could not be saved to the local cache.")
            pending.set_result(serialized)
            return obj
        except BaseException as exc:
            pending.set_exception(exc)
            raise
        finally:
            with self._requests_lock:
                del self._in_flight[key]

    def transcribe(self, image: bytes, hint: str = "", image_id: str | None = None) -> str:
        """Verbatim OCR of a page image (used for scanned PDFs and photos)."""

        class Transcript(BaseModel):
            text: str

        system = (
            "You transcribe scanned construction documents. Copy every word and number exactly as printed, "
            "top to bottom. Keep line breaks. For tables, write one row per line with ' | ' between cells. "
            "Do not summarize, translate, correct spelling or add anything that is not printed on the page. "
            "Write [illegible] for text you cannot read."
        )
        out = self.json(system=system, prompt=f"Transcribe this page. {hint}".strip(), schema=Transcript, images=[image],
                        image_ids=[image_id] if image_id else None, task="ocr")
        return out.text


_llm: LLM | None = None
_llm_lock = threading.Lock()


def get_llm() -> LLM:
    global _llm
    with _llm_lock:
        if _llm is None:
            _llm = LLM()
        return _llm


def reset_llm() -> None:
    global _llm
    with _llm_lock:
        _llm = None
