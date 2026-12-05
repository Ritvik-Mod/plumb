"""Command line: `plumb --help`."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Plumb: procurement agents whose answers you can check.")
err = Console(stderr=True)


def _emit(obj, out: Path | None) -> None:
    text = obj.model_dump_json(indent=2) if hasattr(obj, "model_dump_json") else json.dumps(obj, indent=2, default=str)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
        err.print(f"[green]wrote[/green] {out}")
    else:
        print(text)


@app.command()
def doctor():
    """Show which model provider is configured and whether a key was found (the key is never printed)."""
    from .config import settings

    s = settings()
    t = Table(show_header=False)
    t.add_row("provider", s.provider)
    t.add_row("model", s.model)
    t.add_row("api key", "[green]found[/green]" if s.api_key() else "[red]missing[/red] (see .env.example)")
    t.add_row("offline replay", "on" if s.offline else "off")
    t.add_row("rate limit", f"{s.rpm} requests/min")
    t.add_row("cache", str(s.cache_dir))
    t.add_row("today", s.today.isoformat())
    t.add_row("handoff below", f"{s.handoff_threshold:.2f}")
    err.print(t)


@app.command()
def models():
    """List the models your key can use (Gemini only)."""
    from .config import settings

    s = settings()
    if s.provider != "gemini":
        raise typer.BadParameter("Model listing is only wired up for Gemini.")
    from google import genai

    client = genai.Client(api_key=s.api_key())
    for m in client.models.list():
        actions = getattr(m, "supported_actions", None) or []
        if "generateContent" in actions:
            print(m.name.removeprefix("models/"))


@app.command()
def ingest(path: Path, ocr: bool = typer.Option(False, help="Read scanned pages with the model.")):
    """Show the page-numbered text Plumb extracts from a file (what citations point at)."""
    from .ingest import load_document

    llm = None
    if ocr:
        from .llm import get_llm

        llm = get_llm()
    doc = load_document(path, llm)
    for p in doc.pages:
        err.rule(f"{doc.doc_id} page {p.number} ({p.source})")
        print(p.text)


if __name__ == "__main__":
    app()
