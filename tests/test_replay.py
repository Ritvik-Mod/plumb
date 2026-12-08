"""A recorded run replays without an API key; anything not recorded fails with a clear message."""

import json
import threading
from concurrent.futures import Future, ThreadPoolExecutor

import pytest
from pydantic import BaseModel

from plumb.config import PROVIDER_KEYS, Settings
from plumb.llm.core import LLM, Cache, LLMError, OfflineCacheMiss, Usage, metered


class Answer(BaseModel):
    text: str


@pytest.fixture
def no_keys(monkeypatch):
    for keys in PROVIDER_KEYS.values():
        for k in keys:
            monkeypatch.delenv(k, raising=False)


def test_recorded_responses_replay_without_a_key(tmp_path, no_keys):
    s = Settings(provider="gemini", model="m", cache_dir=tmp_path / "local", replay_dir=tmp_path / "replay#1")
    llm = LLM(Settings(provider="gemini", model="m", cache_dir=tmp_path / "scratch", replay_dir=tmp_path / "none"))
    key = llm._key("json", "gemini", "m", "sys", "hello", json.dumps(Answer.model_json_schema(), sort_keys=True), "pdf:abc:p1:x2.0")
    Cache(s.replay_dir / "llm.sqlite").put(key, Answer(text="recorded").model_dump_json(), "m")

    fresh = LLM(s)  # a judge's machine: empty local cache, the recording shipped in replay/
    out = fresh.json(system="sys", prompt="hello", schema=Answer, images=[b"pixels differ here"], image_ids=["pdf:abc:p1:x2.0"])
    assert out.text == "recorded" and fresh.stats["cache_hits"] == 1
    with pytest.raises(OfflineCacheMiss, match="no API key"):
        fresh.json(system="sys", prompt="something new", schema=Answer)


def test_configured_keyless_endpoint_respects_offline_and_cache_isolation(tmp_path, no_keys, monkeypatch):
    monkeypatch.delenv("PLUMB_PROVIDER", raising=False)
    monkeypatch.setenv("PLUMB_OPENAI_BASE_URL", "http://127.0.0.1:11434/v1")
    s = Settings(model="local-model", cache_dir=tmp_path / "cache", replay_dir=tmp_path / "replay", offline=False)
    assert s.provider == "openai"
    assert s.live_available

    class FakeProvider:
        def generate_json(self, **kwargs):
            return Answer(text="local result"), Usage(input_tokens=12, output_tokens=3)

    llm = LLM(s)
    monkeypatch.setattr(llm, "_get_provider", FakeProvider)
    params = dict(system="sys", prompt="hello", schema=Answer)
    with metered("test") as meter:
        assert llm.json(**params).text == "local result"
    assert meter.calls == 1
    assert "Cost is unavailable" in meter.warnings[0]

    s.offline = True
    assert not s.live_available
    assert llm.json(**params).text == "local result"
    s.openai_base_url = "http://127.0.0.1:8001/v1"
    with pytest.raises(OfflineCacheMiss, match="offline mode is enabled"):
        llm.json(**params)


def test_offline_replay_skips_invalid_local_row_without_writing(tmp_path, no_keys):
    s = Settings(provider="gemini", model="m", cache_dir=tmp_path / "local", replay_dir=tmp_path / "replay", offline=True)
    probe = LLM(s)
    assert not s.cache_dir.exists()
    signature = json.dumps(Answer.model_json_schema(), sort_keys=True)
    key = probe._key("json", s.provider, s.model, "sys", "hello", signature)
    local_db = s.cache_dir / "llm.sqlite"
    Cache(local_db).put(key, '{"oops":1}', "m")
    Cache(s.replay_dir / "llm.sqlite").put(key, Answer(text="good record").model_dump_json(), "m")

    with metered("test") as meter:
        assert LLM(s).json(system="sys", prompt="hello", schema=Answer).text == "good record"
    assert meter.cache_hits == 1
    assert meter.warnings == ["A recorded model response was invalid and was skipped."]
    assert Cache(local_db, readonly=True).get(key) == '{"oops":1}'


def test_matching_concurrent_requests_make_one_call_and_return_independent_models(tmp_path, no_keys, monkeypatch):
    s = Settings(provider="openai", model="fixture", openai_base_url="http://127.0.0.1:8999/v1",
                 cache_dir=tmp_path / "local", replay_dir=tmp_path / "replay", offline=False)
    llm = LLM(s)
    queries = []
    ready = threading.Barrier(8)
    waiting = threading.Barrier(8)

    class ObservedFuture(Future):
        def result(self, timeout=None):
            waiting.wait(timeout=5)
            return super().result(timeout)

    class Provider:
        def generate_json(self, *, max_tokens, **kwargs):
            queries.append(max_tokens)
            if max_tokens == 800:
                waiting.wait(timeout=5)
            return Answer(text=str(max_tokens)), Usage()

    monkeypatch.setattr("plumb.llm.core.Future", ObservedFuture)
    monkeypatch.setattr(llm, "_get_provider", Provider)
    monkeypatch.setattr(llm, "_throttle", lambda: None)

    def query(_):
        ready.wait(timeout=5)
        with metered("test") as meter:
            out = llm.json(system="sys", prompt="hello", schema=Answer, max_tokens=800)
        return out, meter.calls

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(query, range(8)))
    assert queries == [800]
    assert sum(calls for _, calls in results) == 1
    assert len({id(result) for result, _ in results}) == 8

    assert llm.json(system="sys", prompt="hello", schema=Answer, max_tokens=900).text == "900"
    assert queries == [800, 900]


def test_failed_model_call_can_be_retried(tmp_path, no_keys, monkeypatch):
    s = Settings(provider="openai", model="fixture", openai_base_url="http://127.0.0.1:8999/v1",
                 cache_dir=tmp_path / "local", replay_dir=tmp_path / "replay", offline=False)
    llm = LLM(s)
    responses = iter([None, Answer(text="after retry")])

    class Provider:
        def generate_json(self, **kwargs):
            if (answer := next(responses)) is None:
                raise LLMError("Model temporarily unavailable")
            return answer, Usage()

    monkeypatch.setattr(llm, "_get_provider", Provider)
    monkeypatch.setattr(llm, "_throttle", lambda: None)
    with pytest.raises(LLMError, match="temporarily unavailable"):
        llm.json(system="sys", prompt="hello", schema=Answer)
    assert llm.json(system="sys", prompt="hello", schema=Answer).text == "after retry"
