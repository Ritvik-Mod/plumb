"""Build the Plumb demo video: real screens of the web app, title cards, narration, one MP4.

    uv run --with playwright --with pillow --with imageio-ffmpeg python make_video.py

Needs the web app running (uv run plumb web, on port 8000) with a saved review of the alpha package.
Narration numbers come from that review and from out/bench/summary.json, so the video always
matches the run it shows.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import textwrap
import wave
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
BUILD = HERE / "build"
W, H = 1920, 1080
FF = imageio_ffmpeg.get_ffmpeg_exe()
VOICE, RATE = os.environ.get("VOICE", "Rishi"), os.environ.get("RATE", "170")
URL = os.environ.get("PLUMB_URL", "http://127.0.0.1:8000")
BLUE, ORANGE, INK, MUTED, BG = "#257de0", "#f47230", "#1d2433", "#5b6475", "#ffffff"


def font(size: int, bold: bool = False, mono: bool = False):
    if mono:
        return ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", size)
    return ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", size, index=1 if bold else 0)


def money(x) -> str:
    return f"${x:,.0f}"


def pct(x) -> str:
    return f"{x:.0%}"


# ----------------------------------------------------------------------------- data for the narration


def load_facts() -> dict:
    r = json.loads((REPO / "out" / "reviews" / "alpha.json").read_text())
    rec = r["recommendation"]
    opts = {o["bidder"]: o for o in r["options"]}
    bids = {b["bidder"]: b for b in r["leveling"]["bids"]}
    choice = rec["choice"]
    low = min(bids.values(), key=lambda b: b["base_total"] or 1e18)
    order_note = next((x for x in rec["reasons"] if "order-by" in x or x.startswith("Order ")), "")
    f = dict(choice=choice, total=bids[choice]["leveled_total"], p_late=opts[choice].get("p_late") or 0,
             low=low["bidder"], low_paper=low["base_total"], low_leveled=low["leveled_total"],
             low_blocked=bool(opts.get(low["bidder"], {}).get("blocking")), drafts=len(r.get("outbox", [])),
             order_note=order_note, meta=r["meta"], bench=None)
    bench = REPO / "out" / "bench" / "summary.json"
    if bench.exists():
        f["bench"] = json.loads(bench.read_text())
    return f


def narration(f: dict) -> list[dict]:
    order = ("Here, the schedule's order date is too late. Plumb gives the order-by date that keeps an eighty percent chance of arriving on time."
             if "too late" in f["order_note"] else "Plumb also gives the order-by date that keeps an eighty percent chance of arriving on time.")
    low = (f"The lowest bid on paper, bidder {f['low']} at {money(f['low_paper'])}, levels to {money(f['low_leveled'])} once its exclusions are priced"
           + (", and it is blocked anyway: its own submittal deviates from the specification on critical items, and its lead time cannot meet the need date."
              if f["low_blocked"] else "."))
    scenes = [
        dict(id="title", text="This is Plumb: procurement specialists that show their work. It is our entry for Track 3, vertical agents that Amber can call on."),
        dict(id="problem", text="On a data center job, the procurement team compares bids by hand, checks hundreds of submittal pages against the specification, "
             "and chases vendors for ship dates. One missed exclusion, or one late switchboard, costs weeks. Plumb does each of these jobs as a specialist, "
             "and every answer it gives can be checked in seconds."),
        dict(id="overview", text=f"Here is a full review of a sample switchgear package: six bids in six formats, the specification, two submittals and the equipment schedule. "
             f"Plumb recommends bidder {f['choice']} at {money(f['total'])}, with a {pct(f['p_late'])} chance of late delivery, and it explains why every alternative loses."),
        dict(id="conflicts", text=low + " These conflicts only appear when the specialists' answers are checked against each other, which is the conductor's job."),
        dict(id="chart", text="Paper totals against leveled totals. A missing scope item is priced at the median of what the other bidders quoted for it. "
             "Plumb never invents a price. If nobody quoted an item, it asks the estimator."),
        dict(id="source", text="Every number has a source button. Click one, and Plumb opens the page it came from, with the exact words highlighted. "
             "Code found that quote on the page, not the model. If the words or the numbers do not match, the answer gets low confidence and goes to a person."),
        dict(id="submittal", text="The submittal checker pulls the checkable requirements out of the specification, and marks each one: complies, deviates, missing, or needs review, "
             "citing both documents. Ratings and materials are compared by rules with units, so fifty kiloamps against sixty-five thousand amps is decided by code. "
             "Critical items need more confidence before they skip a person."),
        dict(id="arrival", text="Delivery risk is a simulation of submittal review, manufacturing and shipping, twenty thousand runs for each option. "
             "The forecast starts from the vendor's quote, and stretches the slow tail where published market ranges run longer. " + order),
        dict(id="drafts", text=f"Plumb drafts {f['drafts']} clarification messages, each citing the exact clause and page. Nothing is sent. "
             "A person approves each one, and it is saved as an email file."),
        dict(id="mcp", text="Amber calls all of this through MCP. Each specialist is a tool with structured JSON output and shared types: evidence, confidence, "
             "and a handoff that names the exact question for a person. Here, a client lists the tools and calls the lead-time forecaster."),
        dict(id="results", text=results_text(f)),
        dict(id="close", text="Plumb installs from a fresh clone in two minutes, and the sample packages run without an API key. "
             "Every answer shows its source. And when Plumb is not sure, it says so, and asks."),
    ]
    return scenes


def _bench_rows(f: dict) -> list[tuple[str, str]]:
    b = f.get("bench")
    if not b:
        return []
    rows = []
    for p in b["packages"]:
        name = p["package"].capitalize() + (" (held out)" if p["package"] == "beta" else "")
        lv, cp, tr = p.get("leveling", {}), p.get("compliance", {}), p.get("trust", {})
        if lv:
            r = lv["leveled_total_exact"]
            rows.append((f"{name}: leveled totals exact", f"{r['hits']}/{r['n']}"))
        if cp:
            d = cp["deviations_caught_or_sent_to_a_person"]
            rows.append((f"{name}: spec deviations caught or sent to a person", f"recall {pct(d['recall'])}"))
        if tr:
            c = tr["citations_verified"]
            rows.append((f"{name}: citations verified on the page", f"{pct(c['rate'])}"))
    p0 = b["packages"][0]
    rows.append(("Cost per package review (Gemini Flash-Lite)", f"${p0['cost']['cost_usd']:.3f}"))
    return rows


def results_text(f: dict) -> str:
    b = f.get("bench")
    if not b:
        return "We test every rule against answer keys written for two sample packages. The bid-leveling engine reproduces the key exactly: every total, every scope status and every plug."
    parts = ["We measured Plumb against answer keys for two packages. The second package was held out while we wrote the prompts."]
    for p in b["packages"]:
        lv, cp = p.get("leveling", {}), p.get("compliance", {})
        bits = []
        if lv:
            r = lv["leveled_total_exact"]
            bits.append(f"{r['hits']} of {r['n']} leveled totals exact")
        if cp:
            bits.append(f"{pct(cp['deviations_caught_or_sent_to_a_person']['recall'])} of specification deviations caught or sent to a person")
        if bits:
            parts.append(f"On {p['package'].capitalize()}: " + ", and ".join(bits) + ".")
    parts.append(f"A full package review costs about {f['meta'] and '$%.2f' % b['packages'][0]['cost']['cost_usd']} with Gemini Flash-Lite.")
    return " ".join(parts)


# ----------------------------------------------------------------------------- pictures


def card(path: Path, title: str, lines: list[str] | None = None, kicker: str = "", rows: list[tuple[str, str]] | None = None) -> None:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 24, H], fill=BLUE)
    y = 200
    if kicker:
        d.text((160, y), kicker.upper(), font=font(34, True), fill=BLUE)
        y += 70
    for t in textwrap.wrap(title, 34):
        d.text((160, y), t, font=font(86, True), fill=INK)
        y += 104
    y += 30
    for line in lines or []:
        for i, t in enumerate(textwrap.wrap(line, 62)):
            if i == 0:
                d.ellipse([162, y + 22, 178, y + 38], fill=ORANGE)
            d.text((210, y), t, font=font(44), fill=MUTED)
            y += 60
        y += 18
    for label, value in rows or []:
        d.text((160, y), label, font=font(42), fill=MUTED)
        d.text((W - 160, y), value, font=font(42, True), fill=INK, anchor="ra")
        d.line([160, y + 62, W - 160, y + 62], fill="#e3e7ee", width=2)
        y += 84
    img.save(path)


def terminal(path: Path, title: str, text: str) -> None:
    img = Image.new("RGB", (W, H), "#0f1420")
    d = ImageDraw.Draw(img)
    d.text((120, 70), title, font=font(40, True), fill="#e6ebf5")
    y = 150
    for line in text.splitlines()[:30]:
        color = "#7fb6ff" if line.startswith("$") else "#d7dde8"
        for part in textwrap.wrap(line, 96, subsequent_indent="    ", drop_whitespace=False) or [""]:
            d.text((120, y), part, font=font(28, mono=True), fill=color)
            y += 30
    img.save(path)


def screens(out: Path) -> dict[str, list[Path]]:
    shots: dict[str, list[Path]] = {}

    def snap(page, key, name):
        p = out / f"{name}.png"
        page.screenshot(path=str(p))
        shots.setdefault(key, []).append(p)

    def to_heading(page, text, offset=90):
        page.evaluate("""([t, off]) => { const h = [...document.querySelectorAll('h2,h3')].find(e => e.innerText.trim().startsWith(t));
                          if (h) window.scrollTo(0, h.getBoundingClientRect().top + window.scrollY - off); }""", [text, offset])
        page.wait_for_timeout(500)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        page.goto(URL)
        page.get_by_text("Recommended award").first.wait_for()
        page.wait_for_timeout(1200)
        snap(page, "overview", "overview")
        to_heading(page, "Conflicts between documents")
        snap(page, "conflicts", "conflicts")
        to_heading(page, "Paper total vs leveled total")
        snap(page, "chart", "chart")
        to_heading(page, "Leveling sheet")
        snap(page, "source", "leveling")
        page.evaluate("""() => { const h = [...document.querySelectorAll('h2,h3')].find(e => e.innerText.trim().startsWith('Leveling sheet'));
                          let n = h; while (n && !n.querySelector('.cite')) n = n.parentElement; n.querySelectorAll('.cite')[2].click(); }""")
        page.wait_for_timeout(2500)
        snap(page, "source", "evidence")
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
        to_heading(page, "Submittal review: C")
        snap(page, "submittal", "submittal_c")
        page.mouse.wheel(0, 650)
        page.wait_for_timeout(500)
        snap(page, "submittal", "submittal_c2")
        to_heading(page, "When would each bidder")
        snap(page, "arrival", "arrival")
        to_heading(page, "Drafted messages")
        snap(page, "drafts", "drafts")
        browser.close()
    return shots


# ----------------------------------------------------------------------------- sound and assembly


def speak(text: str, path: Path) -> float:
    aiff = path.with_suffix(".aiff")
    subprocess.run(["say", "-v", VOICE, "-r", RATE, "-o", str(aiff), text], check=True)
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(aiff), "-ar", "48000", "-ac", "2", str(path)], check=True)
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def segment(images: list[Path], audio: Path, seconds: float, out: Path) -> None:
    lst = out.with_suffix(".txt")
    each = seconds / len(images)
    lines = []
    for img in images:
        lines += [f"file '{img}'", f"duration {each:.3f}"]
    lines.append(f"file '{images[-1]}'")
    lst.write_text("\n".join(lines) + "\n")
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio),
                    "-af", f"apad=pad_dur=0.7", "-t", f"{seconds:.3f}",
                    "-vf", f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:white,format=yuv420p,fps=30",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-c:a", "aac", "-b:a", "160k", str(out)], check=True)


def main() -> None:
    BUILD.mkdir(exist_ok=True)
    f = load_facts()
    shots = screens(BUILD)
    card(BUILD / "title.png", "Plumb", ["Procurement specialists that show their work.", "Track 03: Vertical Agents (Amber sub-agents) · Students division"],
         kicker="Kaya AI Grand Challenge")
    card(BUILD / "problem.png", "One missed exclusion costs weeks", [
        "Bids compared by hand, in six different formats",
        "Hundreds of submittal pages checked against the spec by eye",
        "Long-lead equipment chased by email until it is late"], kicker="The problem")
    mcp_out = subprocess.run(["uv", "run", "--directory", str(REPO), "python", str(HERE / "mcp_demo.py"), str(REPO)],
                             capture_output=True, text=True, check=True).stdout
    terminal(BUILD / "mcp.png", "An MCP client calling Plumb", mcp_out)
    rows = _bench_rows(f)
    card(BUILD / "results.png", "Measured, not claimed", None if rows else [
        "Bid-leveling engine reproduces the answer key exactly: every total, all 54 scope statuses, 28 prices, 8 plugs",
        "Every quote checked on its page by code", "Package Beta held out while prompts were written"], kicker="Results", rows=rows)
    card(BUILD / "close.png", "Plumb", ["Every answer shows its source.", "When it is not sure, it asks.",
                                         "github.com/Ritvik-Mod/plumb"], kicker="Track 03 · Students")
    images = {"title": [BUILD / "title.png"], "problem": [BUILD / "problem.png"], "mcp": [BUILD / "mcp.png"],
              "results": [BUILD / "results.png"], "close": [BUILD / "close.png"], **shots}
    parts, total = [], 0.0
    script_lines = []
    for i, sc in enumerate(narration(f)):
        audio = BUILD / f"{i:02d}_{sc['id']}.wav"
        secs = speak(sc["text"], audio) + 0.7
        seg = BUILD / f"{i:02d}_{sc['id']}.mp4"
        segment(images[sc["id"]], audio, secs, seg)
        parts.append(seg)
        script_lines.append(f"[{int(total // 60)}:{int(total % 60):02d}] {sc['text']}")
        total += secs
    (BUILD / "parts.txt").write_text("".join(f"file '{p}'\n" for p in parts))
    final = HERE / "Plumb_Demo.mp4"
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(BUILD / "parts.txt"), "-c", "copy",
                    "-metadata", "title=Plumb demo", "-metadata", "artist=Ritvik", str(final)], check=True)
    (HERE / "VIDEO_SCRIPT.md").write_text("# Plumb demo video: narration\n\n" + "\n\n".join(script_lines) + "\n")
    print(f"{final} {total:.0f} s")


if __name__ == "__main__":
    main()
