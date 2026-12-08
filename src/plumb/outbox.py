"""Approval-gated outbox. Plumb drafts messages; a person approves them; nothing is ever sent automatically.

Each draft's id is a hash of its recipient, subject and body, so running the same
review twice never queues the same message twice. "Sending" an approved draft writes
an .eml file to out/sent/ for the buyer's own mail client: Plumb holds no mail credentials.
"""

from __future__ import annotations

import hashlib
import json
import os
from contextlib import contextmanager
from datetime import datetime
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from .config import REPO_ROOT
from .schemas import OutboxDraft

OUT = Path(REPO_ROOT) / "out"
BOX = OUT / "outbox.json"


def make_draft(to: str, subject: str, body: str, reason: str) -> OutboxDraft:
    key = hashlib.sha256(f"{to}\x00{subject}\x00{body}".encode()).hexdigest()[:16]
    return OutboxDraft(draft_id=key, to=to, subject=subject, body=body, reason=reason)


def _load() -> dict[str, OutboxDraft]:
    if not BOX.exists():
        return {}
    return {d["draft_id"]: OutboxDraft(**d) for d in json.loads(BOX.read_text(encoding="utf-8"))}


def _save(box: dict[str, OutboxDraft]) -> None:
    _write(BOX, json.dumps([d.model_dump() for d in box.values()], indent=2).encode("utf-8"))


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".write-", dir=path.parent) as directory:
        staged = Path(directory) / path.name
        staged.write_bytes(data)
        staged.replace(path)


@contextmanager
def _lock_updates():
    """Serialize load-and-save operations across the web, CLI and MCP processes."""
    BOX.parent.mkdir(parents=True, exist_ok=True)
    with BOX.with_suffix(".lock").open("a+b") as lock:
        if os.name == "nt":
            from msvcrt import LK_LOCK, locking

            lock.seek(0)
            locking(lock.fileno(), LK_LOCK, 1)
        else:
            from fcntl import LOCK_EX, flock

            flock(lock.fileno(), LOCK_EX)
        yield


def queue(drafts: list[OutboxDraft]) -> list[OutboxDraft]:
    """Add drafts awaiting approval; a draft already in the outbox keeps its current status."""
    if not drafts:
        return []
    with _lock_updates():
        box = _load()
        old_count = len(box)
        for d in drafts:
            box.setdefault(d.draft_id, d)
        if len(box) != old_count:
            _save(box)
        return [box[d.draft_id] for d in drafts]


def list_drafts(status: str | None = None) -> list[OutboxDraft]:
    return [d for d in _load().values() if status is None or d.status == status]


def decide(draft_id: str, approve: bool) -> OutboxDraft:
    """Record a person's decision. Approving writes the message to out/sent/ as an .eml file; nothing is emailed."""
    with _lock_updates():
        box = _load()
        if draft_id not in box:
            raise KeyError(f"No draft {draft_id} in the outbox.")
        d = box[draft_id]
        if d.status in ("sent", "discarded"):
            return d
        if not approve:
            d.status = "discarded"
        else:
            msg = EmailMessage()
            msg["To"], msg["Subject"] = d.to, d.subject
            msg["Date"] = format_datetime(datetime.now().astimezone())
            msg.set_content(d.body)
            _write(OUT / "sent" / f"{d.draft_id}.eml", bytes(msg))
            d.status = "sent"
        _save(box)
        return d
