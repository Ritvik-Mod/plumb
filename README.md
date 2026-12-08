# Plumb

**Procurement specialists that show their work.**

Plumb is a suite of specialist agents for construction procurement. Give it a bid package: the RFQ,
the bids (PDF, scanned PDF, email or Excel), the specification, the submittals and the schedule. It
levels the bids on a common scope, checks each submittal against the spec line by line, forecasts
lead times and the chance of late delivery, and recommends an award with reasons an estimator can
check. Every number links to the page and the words it came from. When Plumb is not sure, it says
so and names the question a person has to answer.

Kaya AI Grand Challenge, **Track 03: Vertical Agents (Amber sub-agents)**, Students division.

```
RFQ + bids ───────► level_bids ─────────┐
spec + submittals ► check_submittal ────┤
quoted lead times ► forecast_lead_time ─┼──► review_package ──► recommendation, conflicts,
schedule ─────────► assess_delivery_risk┘     (cross-checks)      drafted emails for approval
```

## Run it in two minutes

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) (it installs the right Python for you).

```bash
git clone https://github.com/Ritvik-Mod/plumb.git
cd plumb
uv sync
```

The two sample packages ship with a recording of a real model run, so they work **without an API key**:

```bash
uv run plumb review data/packages/alpha     # full review: JSON on stdout, summary on stderr
uv run plumb web                           # the same review in a browser: http://127.0.0.1:8000
```

To review your own documents, get a free key from [Google AI Studio](https://aistudio.google.com/apikey):

```bash
cp .env.example .env                       # then set GEMINI_API_KEY in .env
uv run plumb doctor                        # shows the provider, model and whether the key was found
uv run plumb review path/to/your/package   # a folder with rfq/, bids/, spec/, submittals/, schedule/
```

Each specialist also runs on its own, for example
`uv run plumb level data/packages/alpha/bids/* --rfq data/packages/alpha/rfq/BP-26-01_RFQ_LV_Switchgear.pdf`.
`uv run plumb --help` lists every command.

## Use it from another agent (MCP)

Plumb is an MCP server. Add it to any MCP client:

```json
{
  "mcpServers": {
    "plumb": {
      "command": "uv",
      "args": ["run", "--directory", "/absolute/path/to/plumb", "plumb", "serve"]
    }
  }
}
```

Or serve it over HTTP with `uv run plumb serve --http --port 8765`, and try the tools in the
MCP Inspector with `npx @modelcontextprotocol/inspector uv run plumb serve`.

| Tool | What it does | Input | Output |
|---|---|---|---|
| `review_package` | Runs every specialist on one package, cross-checks their answers, recommends an award and drafts clarification emails | a package folder, or the files | `PackageReview` |
| `level_bids` | Lines bids up on the RFQ's scope; finds exclusions, silent items, spec qualifications, arithmetic errors, validity and escalation terms; prices gaps from the other bidders' quotes | RFQ and bids (PDF, scan, email, Excel) | `BidLevelingReport` |
| `check_submittal` | Pulls the spec's checkable requirements and marks each one complies, deviates, missing or needs review, citing both documents; stamps the submittal | spec and submittal | `ComplianceReport` |
| `forecast_lead_time` | Turns a vendor's quote and published market ranges into P10 / P50 / P90 weeks, with the reasons | item, category, quoted lead time | `LeadTimeForecast` |
| `assess_delivery_risk` | Simulates submittal review, manufacturing and shipping for each schedule line, ranks what will hold up the job and gives an order-by date | equipment schedule (XLSX or CSV) | `DeliveryRiskReport` |
| `list_outbox`, `decide_draft` | Drafted messages wait for a person; approving one saves an `.eml` file, nothing is sent | | `OutboxDraft` |

All tools share one set of types ([`schemas.py`](src/plumb/schemas.py)): every answer carries
`evidence` (document, page, verbatim quote, and whether code found it), a `confidence` and a
`handoff` (`needs_human`, the reason, and the exact question to ask). One specialist's output is the
next one's input: the conductor feeds leveled lead times to the forecaster, submittal stamps to the
delivery simulation, and spec requirements to the qualification check.

## How Plumb earns trust

- **Quotes are checked by code, not by the model.** The model has to copy the words it relied on.
  [`trust.verify`](src/plumb/trust.py) finds them on the cited page (correcting the page number if the
  quote is elsewhere) and rejects a quote whose wording matches but whose numbers do not, the most
  damaging kind of fabrication. An answer resting on an unverified quote gets low confidence and goes
  to a person.
- **Numbers are checked twice.** Every price or rating in an answer must appear in its quote.
  Totals read from a scanned page are read a second time straight from the page image.
- **Rules first, model second.** Unit-aware comparisons (50 kA against 65,000 A, 18 months against
  5 years) and text rules (aluminum against copper, fixed against drawout) decide a verdict where they
  can. The model decides the rest, and every finding says which one decided it.
- **No invented prices.** A missing scope item is priced at the median of what the other bidders
  quoted for it. When no other bidder priced it, Plumb asks the estimator instead of guessing.
- **Confidence from checkable signals**: how the answer was reached, whether its quote was found,
  how well it matched, whether it came from OCR, whether the value checks out, whether two readings
  agree. It is calibrated against the answer keys with `plumb bench --fit`.
- **It asks when it should.** Below 0.70 confidence (0.80 for critical requirements such as ratings, conductor material and listings), or whenever the documents do not settle a
  question, the answer is handed to a person with the question to ask. When an unresolved
  arithmetic error could change which bid wins, the recommendation itself waits for a person.
- **Nothing leaves without a person.** Clarification emails are drafted with the exact clause and
  page, and wait for approval.

## Results

<!-- RESULTS:START -->
Measured results are added here after the recorded run. Reproduce them with `uv run plumb bench`.
<!-- RESULTS:END -->

## Models, cost and time

<!-- COST:START -->
Filled in from the recorded run.
<!-- COST:END -->

Any provider works by changing one setting in `.env`: Gemini (default), Anthropic, or any
OpenAI-compatible endpoint, which includes a model served on your own machine. Only Gemini
Flash-Lite has been benchmarked.

## Data

Everything here is either public or made up for this project. No client data is used, and every
company, person, address (`.example`) and phone number (555) in the samples is fictional.

- **Two sample packages** in [`data/packages`](data/packages). *Alpha*: 480 V switchgear for a data
  hall, six bids (letter PDF, table PDF, email, a proposal with alternates, a scan with no text layer,
  an Excel bid form), two submittals and an equipment schedule. *Beta*: switchboards for a second
  project, four bids and two submittals. Prompts were developed on Alpha only; **Beta is held out**.
- **Answer keys** in each package's `truth/` folder, written by the same scripts that generate the
  documents from one manifest ([`manifest.yaml`](data/packages/manifest.yaml)), so every price, plug,
  exclusion, deviation and page number is known exactly. How they were built:
  [`DATA_bids.md`](data/packages/DATA_bids.md), [`DATA_specs.md`](data/packages/DATA_specs.md).
- **Specifications** are project editions of the US government's public-domain UFGS guide specs
  26 23 00 (low-voltage switchgear) and 26 24 13 (switchboards), from the Whole Building Design Guide.
- **Lead-time references** for 15 equipment categories in
  [`lead_time_refs.yaml`](src/plumb/data/lead_time_refs.yaml): manufacturer lead-time guides,
  contractor and consultant market reports, each figure with its publisher, date, link and a verbatim
  quote that was checked on the page. Readable version: [`docs/sources/lead_times.md`](docs/sources/lead_times.md).
  A category with no reliable public source (CRAC units) returns no forecast and asks for a vendor quote.

## Limits

- The sample documents are generated. They are modelled on real formats, but real bids are messier.
- Lead-time references are a public snapshot from late 2026, and thin for some categories.
- The delivery simulation uses fixed industry ranges for review, resubmittal and shipping times,
  not a company's own history.
- On Gemini's free tier (15 requests a minute) a full live review takes minutes. Recorded runs replay
  in seconds.
- Scanned documents are read by the model. Totals are read twice, but handwriting is out of scope.

## Develop

```bash
uv run pytest                     # unit and integration tests, no key needed
uv run plumb bench                # score live runs against the answer keys
uv run plumb bench alpha --saved out/reviews/alpha.json   # score a saved review
```

```
src/plumb/
  agents/      bids.py, compliance.py, leadtime.py, risk.py, conductor.py
  trust.py     quote verification          confidence.py   signals, calibration, handoff
  llm/         provider-agnostic client, cache and replay
  server.py    MCP server                  cli.py          command line
  web/         local web app               bench.py        benchmark against the answer keys
data/packages/ sample packages with answer keys     scripts/  the generators that built them
```
