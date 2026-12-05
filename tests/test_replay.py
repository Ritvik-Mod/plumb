"""A recorded run replays without an API key; anything not recorded fails with a clear message."""

import json

import pytest
from pydantic import BaseModel

from plumb.config import PROVIDER_KEYS, Settings
from plumb.llm.core import LLM, Cache, OfflineCacheMiss


class Answer(BaseModel):
    text: str


@pytest.fixture
def no_keys(monkeypatch):
    for keys in PROVIDER_KEYS.values():
        for k in keys:
            monkeypatch.delenv(k, raising=False)


def test_recorded_responses_replay_without_a_key(tmp_path, no_keys):
    s = Settings(provider="gemini", model="m", cache_dir=tmp_path / "local", replay_dir=tmp_path / "replay")
    llm = LLM(Settings(provider="gemini", model="m", cache_dir=tmp_path / "scratch", replay_dir=tmp_path / "none"))
    key = llm._key("json", "gemini", "m", "sys", "hello", json.dumps(Answer.model_json_schema(), sort_keys=True), "pdf:abc:p1:x2.0")
    Cache(tmp_path / "replay" / "llm.sqlite").put(key, Answer(text="recorded").model_dump_json(), "m")

    fresh = LLM(s)  # a judge's machine: empty local cache, the recording shipped in replay/
    out = fresh.json(system="sys", prompt="hello", schema=Answer, images=[b"pixels differ here"], image_ids=["pdf:abc:p1:x2.0"])
    assert out.text == "recorded" and fresh.stats["cache_hits"] == 1
    with pytest.raises(OfflineCacheMiss, match="no API key"):
        fresh.json(system="sys", prompt="something new", schema=Answer)
