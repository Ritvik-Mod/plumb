"""A recorded run replays without an API key; anything not recorded fails with a clear message."""

import json

import pytest
from pydantic import BaseModel

from plumb.config import PROVIDER_KEYS, Settings
from plumb.llm.core import LLM, Cache, OfflineCacheMiss, Usage, metered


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
