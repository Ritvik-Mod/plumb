# Handover: finishing Plumb for the Kaya AI Grand Challenge

Read this whole file before changing anything. It says what Plumb is, what is finished, what is
left (in order, with exact commands), and the rules the submission must follow.

> **Delete this file before the repository is made public.** It is internal team notes.

---

## 1. Deadline and what must be submitted

- **Deadline: Tuesday 8 Dec 2026, 11:59 PM IST** (extended from 6 Dec; see the Devpost updates page:
  https://kaya-ai-grand-challenge.devpost.com/updates). Submission happens on Devpost; the team owner
  (Ritvik) submits.
- Entry: **Track 03, Vertical Agents (Amber sub-agents)**, **Students division**.
- Required, or the entry is ineligible: a working **repo link with a README**, a **demo video of 5 minutes or
  less** (YouTube/Vimeo link), an **8-10 slide deck**, and **team names + colleges** (these go only in the
  Devpost form, never in the repo).
- Judging weights (Resources page): **accuracy 40%, customer value 30%, trustworthiness 20%, build
  quality 10%.** Judges actually install and run the agents on realistic examples, so a clean install and
  "not sure, ask a person" beat a confident wrong answer.
- Rules from the brief that Plumb already follows and must keep following: structured JSON output; runs as
  an MCP server another agent can call; a source for every answer; a confidence score and a handoff to a
  person when unsure; never makes things up; no built-in answers (works on unseen inputs); README names
  the models used with cost and time per run; shared data formats across tools; public or self-made data,
  with an explanation of how each dataset was built.

## 2. Team rules for this repo

- The repo is **private** until submission. Making it public is the owner's call (Ritvik).
- Commit as yourself with plain, descriptive messages. **No co-author trailers, no "generated with" lines,
  no notes about the tools used to write the code**, in commits, PR text, docs or code comments. Runtime
  model names (Gemini Flash-Lite) are fine where the rules require them (README cost section).
- **Never commit the API key.** It lives only in `.env` (gitignored). Do not print it in logs.
- All companies, people and numbers in the sample data are fictional. Do not add any real client data.

## 3. What Plumb is (one minute)

Plumb is a set of construction-procurement specialists, served over MCP, that Kaya's Amber can call:

| Tool | Job |
|---|---|
| `level_bids` | Reads bids (PDF, scanned PDF, email, Excel), lines them up on the RFQ scope, finds exclusions, silent items, spec qualifications, arithmetic errors, validity and escalation terms, and prices gaps at the median of the other bidders' prices (never invents one) |
| `check_submittal` | Extracts the spec's checkable requirements and marks each complies / deviates / missing / needs review, citing both documents; proposes the review stamp |
| `forecast_lead_time` | Vendor quote + published reference ranges -> P10/P50/P90 weeks |
| `assess_delivery_risk` | Monte Carlo (20,000 draws) over submittal review, manufacturing and shipping for each schedule line -> P(late), arrival dates, order-by date |
| `review_package` | Conductor: runs all of the above on a package, cross-checks them, blocks bids with real problems, recommends an award, drafts clarification emails |
| `list_outbox`, `decide_draft` | Drafts wait for a person; approving one writes an `.eml`, nothing is sent |

Every answer carries `evidence` (doc, page, verbatim quote, verified-by-code flag), `confidence` and
`handoff` (needs_human, reason, the exact question). Types are in `src/plumb/schemas.py`.

### File map

```
src/plumb/
  agents/      bids.py (leveler), compliance.py, leadtime.py, risk.py, conductor.py (review_package), common.py
  trust.py     verifies quotes on the page (rapidfuzz, page correction, number check)
  confidence.py  signals -> confidence, Platt calibration (data/calibration.json), handoff rule
  units.py     unit-aware comparisons, lead-time text parsing
  ingest.py    PDF/scan/email/Excel -> page-numbered text (scans read by the model)
  llm/         provider-agnostic client (Gemini default), SQLite cache, read-only replay
  server.py    MCP server          cli.py    `plumb` command line
  web/         FastAPI app + static/index.html (review UI, click any number to see its page)
  bench.py     scores reviews against the answer keys
  data/        lead_time_refs.yaml (15 categories, sourced and quote-checked)
data/packages/ alpha/ and beta/ sample packages, each with truth/ answer keys and package.yaml (as_of dates)
scripts/       generators that built the sample packages and answer keys (make_*.py)
docs/sources/  readable lead-time sources
tests/         41 tests, no key needed (tests/alpha_fixtures.py stubs the model)
submission/    DEVPOST.md (form text), build_deck.py + deck PPTX/PDF, video/ (make_video.py, mcp_demo.py)
```

## 4. Status

### Done and verified
- All five tools, the conductor, the MCP server (stdio and `--http`), the CLI and the web app work.
  The MCP server was tested with a real MCP client (`submission/video/mcp_demo.py`).
- **41 tests pass** (`uv run pytest`). A fresh clone installs with `uv sync` and passes them.
- The bid-leveling rules reproduce the Alpha answer key **exactly** (every total, 54/54 scope statuses,
  28 prices, 8 plugs, every flag). This was checked with the rules alone; the live model run is not done yet.
- Delivery-risk fixes (latest): it reads the submittal approval date and starts the factory clock there;
  a lead-time cell listing several bids spans all of them and asks which applies; published ranges stretch
  only the slow tail; items past every forecast ask whether they shipped; column headers are matched by
  exact name first, so differently labelled trackers (Beta's) read correctly.
- Handoff rule: below 0.70 confidence goes to a person, and **0.80 for critical requirements**
  (`handoff_bar` in `confidence.py`).
- Benchmark (`plumb bench`) scores leveling, compliance, citations, calibration (ECE), cost and time;
  `--fit` writes the calibration once there are at least 30 scored answers; `--markdown` writes a table.
- Reproducibility: each package's `package.yaml` fixes `as_of`, so results do not drift with today's date.
  A recorded run in `replay/llm.sqlite` lets anyone run the samples without a key (**this file does not
  exist yet**, see step 5.4).
- README is written, except the Results and Cost sections (markers `<!-- RESULTS:START -->` and
  `<!-- COST:START -->`).
- Deck (10 slides) in `submission/`; its Results and Cost slides fill in automatically from
  `out/bench/summary.json` once a live run exists.
- Devpost text drafted in `submission/DEVPOST.md`, with `{{...}}` blanks.
- Demo video pipeline in `submission/video/make_video.py`: films the real web app with a scripted
  browser, adds title cards and narration (macOS `say`, voice Rishi), assembles an MP4 (about 3:45).

### Not done (the critical path)
**Nothing has been run against the live model yet.** No Gemini key was ever added. Prompts are untested
live, so accuracy is unknown. This is the single biggest risk and the first thing to do.

`out/reviews/alpha.json` and `out/bench/summary.json` on the original machine came from an offline test run
with zero model calls; they are not in git, and if you have them, ignore and overwrite them.

## 5. What to do next, in order

Use Python via uv only (`uv sync` once). All commands from the repo root.

### 5.1 Key and model (5 min)
1. Free key from https://aistudio.google.com/apikey (no card). `cp .env.example .env`, set `GEMINI_API_KEY=`.
2. `uv run plumb doctor` must show "api key: found" and mode "live".
3. `uv run plumb models` and confirm `gemini-flash-lite-latest` (the default in `config.py`) is listed. If not,
   pick the current Flash-Lite id and set `PLUMB_MODEL` in `.env`. Check the price in `config.PRICES`
   (`gemini-flash-lite`: $0.10 / $0.40 per million tokens in/out) against Google's pricing page; the free tier
   itself costs nothing, but the README reports what a paid run would cost.
4. Free tier: about 15 requests/minute (Plumb throttles to 14) and a daily request cap. A full package review
   takes minutes live; every response is cached in `.plumb_cache/llm.sqlite`, so reruns are fast and free.

### 5.2 Live run on Alpha, fix what breaks (most of the remaining time)
```
uv run plumb bench alpha          # runs the full review, saves out/reviews/alpha.json, prints the score table
```
- Look at every "no", every low precision/recall and every invented price in the table, and at
  `out/bench/summary.json` (it lists each error).
- Also look at it the way a judge would: `uv run plumb web`, open http://127.0.0.1:8000, click source buttons,
  check the recommendation reads sensibly. Expected story on Alpha: **A recommended at $1,842,600**; C is lowest
  on paper ($1,688,900), levels to $1,788,150 and is blocked (submittal revise-and-resubmit, validity lapse,
  likely late); E has a spec qualification (2.3.2) and is late; B's validity lapses before award; D next best.
- Fix prompts/rules **using Alpha only**. Beta is the held-out package; do not tune on it.
- If you change code, run `uv run pytest` before committing.

### 5.3 Beta once, then calibrate
```
uv run plumb bench beta                                  # held-out run, once
uv run plumb bench --fit                                 # fits calibration on alpha+beta answers (needs >=30)
uv run plumb bench --markdown docs/benchmark.md          # rescore with the calibration (cache hits, fast)
```
Beta's key names no award on purpose: P is cheapest compliant, but R's line items add to less than its stated
total, which could change the winner, so Plumb is expected to hand the recommendation to a person.
Commit `src/plumb/data/calibration.json` and `docs/benchmark.md`.

### 5.4 Record the run so judges need no key
```
mkdir -p replay && cp .plumb_cache/llm.sqlite replay/llm.sqlite
```
Commit `replay/llm.sqlite`. Then test like a judge: clone the repo fresh into another folder, `uv sync`, do
**not** create `.env`, run `uv run plumb review data/packages/alpha` and `uv run plumb web`. Both must work. If a
review fails with "no recorded response", some call was not recorded: rerun that package live, then copy the
cache again.

### 5.5 README results and cost
Fill the two marked sections in `README.md`:
- `<!-- RESULTS:START -->`: paste `docs/benchmark.md` (or its key rows) with one line saying Beta was held out.
- `<!-- COST:START -->`: model id, model calls, tokens, cost per package review and seconds (live, and replayed),
  from the bench table's last rows. Only verified numbers.

### 5.6 Deck
```
cd submission
TEAM="Name (College), Name (College)" uv run --with python-pptx --with pillow python build_deck.py
soffice --headless --convert-to pdf Plumb_Pitch_Deck.pptx
```
Open the PDF and check every slide (results and cost slides should now show live numbers).

### 5.7 Video (about 15 minutes, no recording by a person needed)
```
uv run plumb web &                       # port 8000, serves out/reviews/alpha.json
cd submission/video
uv run --with playwright --with pillow --with imageio-ffmpeg python make_video.py
```
Needs Google Chrome installed and macOS `say` (on another OS, swap `speak()` for any TTS, or record your own
voice over `VIDEO_SCRIPT.md`). Output: `Plumb_Demo.mp4` (gitignored) plus `VIDEO_SCRIPT.md`. Watch it; check
`build/evidence.png` shows the source page with the quote highlighted (with the old offline review it showed
"Source file not available", because those test citations used fixture names; a live review fixes that).
Keep it under 5:00. Upload to YouTube as **unlisted** and put the link in `submission/DEVPOST.md`.

### 5.8 Submit (owner)
1. Fill every `{{...}}` in `submission/DEVPOST.md` (team, video URL, results, cost).
2. Delete `HANDOVER.md`, commit, push.
3. Make the repo public (Settings -> General -> Danger zone), check the README renders and the clone works.
4. Submit on Devpost: Track 03, Students division, repo link, video link, deck PDF, team names and colleges.

## 6. If there is spare time: improvements worth making (in value order)

1. **Accuracy on live runs** (40% of the score): whatever the Alpha bench shows is weakest.
2. Robustness on unseen inputs: judges will bring their own files. Try odd inputs (a bid with no prices, an
   RFQ with no scope table, a schedule CSV with unusual headers) and make sure Plumb hands off cleanly
   instead of crashing. `cli.main` already turns model/input errors into one line.
3. Speed on the free tier: fewer model calls per review (batching requirements per call) helps judges.
4. README polish: a screenshot of the web app near the top.

## 7. Design rules not to break

- **No invented values.** A plug is the median of other bidders' verified prices; with no basis, ask the estimator.
- **Evidence is checked by code** (`trust.verify`). An answer whose quote is not found, or whose numbers are not
  in its quote, gets low confidence and a handoff. Do not bypass this to raise scores.
- **Rules before the model** in compliance (units, text conflict pairs, standards), the model decides the rest,
  and each finding records which decided.
- **Handoff**: NEEDS_REVIEW always goes to a person; otherwise below the bar from `handoff_bar`.
- **Reproducibility**: `as_of` comes from `package.yaml`; do not reintroduce `date.today()` in agents.
- Cache keys include content hashes (and image ids for scans); the replay DB is opened read-only.
- Sample data is generated by `scripts/make_*.py` from `data/packages/manifest.yaml`. Regenerating changes the
  answer keys too; do not hand-edit a document without updating its key.

## 8. Gotchas

- The web server does not auto-reload: restart it after Python changes.
- MCP library is 2.x: client attributes are snake_case (`server_info`, `structured_content`).
- `plumb bench` without `--saved` runs live reviews (uses the cache); `--saved file.json` only scores.
- `out/` is gitignored; reviews and bench output live there.
- Tests stub the model (`tests/alpha_fixtures.py`), so passing tests say nothing about live accuracy.
