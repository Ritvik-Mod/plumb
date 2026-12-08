"""Command line: `plumb --help`."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text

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
    replay = s.replay_dir / "llm.sqlite"
    if replay.is_file():
        from .llm.core import Cache

        t.add_row("recorded run", f"{len(Cache(replay, readonly=True))} responses in {replay.relative_to(s.replay_dir.parent)}")
    else:
        t.add_row("recorded run", "missing")
    mode = "live" if s.live_available else "recorded and cached responses only"
    if s.offline:
        mode += " (PLUMB_OFFLINE=1)"
    t.add_row("mode", mode)
    t.add_row("rate limit", f"{s.rpm} requests/min")
    t.add_row("cache", str(s.cache_dir))
    t.add_row("today", s.today.isoformat())
    t.add_row("handoff below", f"{s.handoff_threshold:.2f}")
    err.print(t)


@app.command()
def models():
    """List the models your key can use (Gemini only)."""
    from .config import settings
    from .llm.core import LLMError

    s = settings()
    if s.provider != "gemini":
        raise typer.BadParameter("Model listing is only wired up for Gemini.")
    from google import genai
    from google.genai.errors import APIError

    key = s.api_key()
    if not key:
        raise LLMError("Set GEMINI_API_KEY in .env to list available Gemini models.")
    try:
        with genai.Client(api_key=key) as client:
            for model in client.models.list():
                if model.name and "generateContent" in (model.supported_actions or []):
                    print(model.name.removeprefix("models/"))
    except APIError as e:
        raise LLMError(f"Gemini model listing failed (HTTP {e.code}). Check the configured key and quota.") from e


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


OUT = typer.Option(None, "--out", "-o", help="Write the JSON here instead of printing it.")


@app.command()
def level(bids: list[Path], rfq: Path = typer.Option(None, help="The RFQ document."), award_date: str = typer.Option(None, help="YYYY-MM-DD"), out: Path = OUT):
    """Level bids (files or a folder) against the RFQ scope."""
    from .agents.bids import level_bids

    _emit(level_bids(bids, rfq=rfq, award_date=award_date), out)


@app.command()
def check(spec: Path, submittal: Path, out: Path = OUT):
    """Check a submittal against a specification section."""
    from .agents.compliance import check_submittal

    _emit(check_submittal(spec, submittal), out)


@app.command()
def forecast(item: str, category: str = typer.Option(None), quoted: str = typer.Option(None, help="e.g. '36-40 weeks ARO'"), out: Path = OUT):
    """Forecast a lead time (P10/P50/P90 weeks)."""
    from .agents.leadtime import forecast_lead_time

    _emit(forecast_lead_time(item, category, quoted), out)


@app.command()
def risk(schedule: Path, as_of: str = typer.Option(None, help="YYYY-MM-DD; defaults to today"), out: Path = OUT):
    """Score an equipment list (xlsx/csv) for late delivery."""
    from .agents.risk import assess_delivery_risk

    _emit(assess_delivery_risk(schedule, as_of=as_of), out)


@app.command()
def review(package_dir: Path, need_by: str = typer.Option(None), award_date: str = typer.Option(None),
           as_of: str = typer.Option(None, help="Evaluate as of this date (default: package.yaml, else today)."), out: Path = OUT):
    """Full package review: leveling, submittals, delivery risk, recommendation and drafted messages."""
    from .agents.conductor import review_package
    from .outbox import queue

    r = review_package(package_dir, need_by=need_by, award_date=award_date, as_of=as_of)
    r.outbox = queue(r.outbox)
    _emit(r, out)
    rec = r.recommendation
    err.rule("Recommendation")
    err.print(f"[bold]{rec.choice or 'no recommendation'}[/bold]  confidence {rec.confidence:.2f}" + ("  [yellow]needs a person[/yellow]" if rec.handoff.needs_human else ""))
    for reason in rec.reasons:
        err.print(f"  - {reason}", markup=False)
    m = r.meta
    err.print(f"[dim]{m.provider}/{m.model}: {m.llm_calls} calls ({m.cache_hits} cached), {m.input_tokens:,} in / {m.output_tokens:,} out tokens, ${m.cost_usd:.4f}, {m.seconds:.1f}s[/dim]")
    for warning in m.warnings:
        err.print(Text(warning, style="yellow"))


outbox_app = typer.Typer(help="Drafted messages awaiting a person's approval.", no_args_is_help=True)
app.add_typer(outbox_app, name="outbox")


@outbox_app.command("list")
def outbox_list(status: str = typer.Option(None, help="awaiting_approval | sent | discarded")):
    from .outbox import list_drafts

    for d in list_drafts(status):
        err.print(f"[bold]{d.draft_id}[/bold] [{d.status}] to {d.to}: {d.subject}")


@outbox_app.command("approve")
def outbox_approve(draft_id: str):
    """Approve a draft: it is written to out/sent/ as an .eml file (never emailed by Plumb)."""
    from .outbox import decide

    _emit(decide(draft_id, True), None)


@outbox_app.command("discard")
def outbox_discard(draft_id: str):
    from .outbox import decide

    _emit(decide(draft_id, False), None)


@app.command()
def bench(
    packages: list[str] = typer.Argument(None, help="Packages under data/packages (default: alpha beta)."),
    saved: list[Path] = typer.Option(None, "--saved", help="Score saved review JSON files instead of running (one per package, in order)."),
    fit: bool = typer.Option(False, help="Fit confidence calibration on the scored answers and save it."),
    markdown: Path = typer.Option(None, help="Also write the results table as Markdown here."),
):
    """Score reviews against the answer keys: accuracy, citations, calibration, cost and time."""
    from .bench import bench as run, to_markdown

    packages = packages or ["alpha", "beta"]
    if saved and len(saved) != len(packages):
        raise typer.BadParameter("Give one --saved file per package.")
    summary = run(packages, saved=saved, fit=fit)
    table = to_markdown(summary)
    if markdown:
        markdown.parent.mkdir(parents=True, exist_ok=True)
        markdown.write_text(table)
        err.print(f"[green]wrote[/green] {markdown}")
    print(table)
    err.print("Details, including every error: out/bench/summary.json")


@app.command()
def web(port: int = 8000):
    """Open the review app at http://127.0.0.1:8000 (click any answer to see its source page)."""
    from .web.app import main

    err.print(f"Plumb is running at [bold]http://127.0.0.1:{port}[/bold]  (Ctrl+C to stop)")
    main(port=port)


@app.command()
def serve(http: bool = typer.Option(False, help="Serve over streamable HTTP instead of stdio."), port: int = 8765):
    """Run the MCP server (stdio by default, for any MCP client)."""
    from .server import main

    main(http=http, port=port)


def main() -> None:
    """Entry point: model and input problems end with one clear line, not a traceback."""
    from .llm.core import LLMError

    try:
        app()
    except (LLMError, ValueError, OSError) as e:
        err.print(Text.assemble((f"{type(e).__name__}: ", "red"), str(e)))
        raise SystemExit(2)


if __name__ == "__main__":
    main()
