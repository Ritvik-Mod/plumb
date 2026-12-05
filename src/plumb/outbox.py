"""Approval-gated outbox. Plumb drafts messages; a person approves them; nothing is ever sent automatically.

Each draft's id is a hash of its recipient, subject and body, so running the same
review twice never queues the same message twice. "Sending" an approved draft writes
an .eml file to out/sent/ for the buyer's own mail client: Plumb holds no mail credentials.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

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
    return {d["draft_id"]: OutboxDraft(**d) for d in json.loads(BOX.read_text())}


def _save(box: dict[str, OutboxDraft]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    BOX.write_text(json.dumps([d.model_dump() for d in box.values()], indent=2))


def queue(drafts: list[OutboxDraft]) -> list[OutboxDraft]:
    """Add drafts awaiting approval; a draft already in the outbox keeps its current status."""
    box = _load()
    for d in drafts:
        box.setdefault(d.draft_id, d)
    _save(box)
    return [box[d.draft_id] for d in drafts]


def list_drafts(status: str | None = None) -> list[OutboxDraft]:
    return [d for d in _load().values() if status is None or d.status == status]


def decide(draft_id: str, approve: bool) -> OutboxDraft:
    """Record a person's decision. Approving writes the message to out/sent/ as an .eml file; nothing is emailed."""
    box = _load()
    if draft_id not in box:
        raise KeyError(f"No draft {draft_id} in the outbox.")
    d = box[draft_id]
    if d.status in ("sent", "discarded"):
        return d  # idempotent: a decided draft stays decided
    if not approve:
        d.status = "discarded"
    else:
        msg = EmailMessage()
        msg["To"], msg["Subject"] = d.to, d.subject
        msg["Date"] = datetime.now().strftime("%a, %d %b %Y %H:%M:%S")
        msg.set_content(d.body)
        sent = OUT / "sent"
        sent.mkdir(parents=True, exist_ok=True)
        (sent / f"{d.draft_id}.eml").write_bytes(bytes(msg))
        d.status = "sent"
    box[draft_id] = d
    _save(box)
    return d
