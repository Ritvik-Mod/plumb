# Devpost submission: copy each field as written

Items marked {{...}} are filled in after the live benchmark run.

## Project name
Plumb

## Elevator pitch (max 200 characters)
Procurement specialists Amber can call: level bids, check submittals against the spec, forecast lead times and late-delivery risk. Every answer cites its page, and it asks a person when unsure.

## Track, challenge, division
- Track: 03 Vertical Agents (Amber sub-agents)
- Challenge: construction procurement specialists (bid leveling, submittal compliance, lead-time forecast, delivery risk)
- Division: Students

## Team (names and colleges)
{{TEAM: name, college for each member}}

## Links
- Repository: https://github.com/Ritvik-Mod/plumb
- Demo video: {{VIDEO_URL}}
- Pitch deck: upload Plumb_Pitch_Deck.pdf

## About the project

### Inspiration
On a data center job, one missed exclusion in a switchgear bid or one late switchboard can cost weeks. Procurement teams still level bids in spreadsheets, check hundreds of submittal pages against the spec by eye, and chase vendors for ship dates. Amber already coordinates this work; what it needs are specialists it can trust with one job each. We built those specialists, and made trust the core of the design: an estimator should be able to check every number in seconds.

### What it does
Plumb is an MCP server with five specialist tools and one conductor:

- **level_bids**: reads bids in any format (letter PDF, table PDF, email, Excel bid form, scanned PDF with no text layer), lines them up on the RFQ's scope, and finds exclusions, items a bidder is silent on, spec qualifications, arithmetic errors, escalation clauses and bids whose validity lapses before award. Missing scope is priced at the median of what the other bidders quoted for it, never guessed; when no one quoted it, Plumb asks the estimator.
- **check_submittal**: pulls the checkable requirements out of the spec and marks each one complies, deviates, missing or needs review, citing the page in both documents, then proposes the review stamp.
- **forecast_lead_time**: turns a vendor's quote and published market ranges (15 equipment categories, each figure with its publisher, date and a quote checked on the page) into P10/P50/P90 weeks.
- **assess_delivery_risk**: simulates submittal review, manufacturing and shipping for every line of the equipment schedule (20,000 draws), and gives the chance of arriving after the required-on-job date and the latest order date that keeps an 80% chance of being on time.
- **review_package** (the conductor): runs all of them on one bid package, cross-checks their answers (a bid whose submittal was rejected, whose qualification conflicts with the spec, whose lead time cannot meet the need date, or whose validity lapses before award is blocked), recommends an award with reasons, and drafts the clarification emails, which wait for a person's approval.

Every answer is structured JSON with shared types: `evidence` (document, page, verbatim quote, and whether code found it on the page), `confidence`, and `handoff` (whether a person must check it, why, and the exact question to ask).

On the sample package, the lowest bid on paper ($1,688,900) levels to $1,788,150 once its exclusions are priced, and is blocked anyway by a rejected submittal, a validity lapse and a 77% chance of late delivery. Plumb recommends the bid at $1,842,600 and says why, with a link to every source line.

### How we built it
- Python 3.12, MCP (stdio and streamable HTTP), FastAPI web app, pdfplumber/pypdfium2 for PDFs, openpyxl for Excel, rapidfuzz for quote verification, NumPy for the simulation.
- Model: Gemini Flash-Lite through the free Google AI Studio tier. The model layer is provider-agnostic (Gemini, Anthropic, or any OpenAI-compatible endpoint, including a local model) and caches every response.
- **Trust layer**: the model must copy the words it relied on; code finds them on the cited page, corrects the page if needed, and rejects a quote whose wording matches but whose numbers differ. Unit-aware rules (50 kA vs 65,000 A, 18 months vs 5 years) and text rules (aluminum vs copper) decide verdicts before the model does. Confidence comes from checkable signals and is calibrated against answer keys; below 0.70 (0.80 for critical requirements) the answer goes to a person with a specific question.
- **Data**: two bid packages we built ourselves from one manifest, so every price, plug, exclusion, deviation and page number has a known answer. The specifications are project editions of the public-domain US UFGS guide specs 26 23 00 and 26 24 13. Prompts were developed on package Alpha only; package Beta is held out.
- **Reproducible**: the sample packages ship with a recording of a real model run, so anyone can run them without an API key.

### Results
{{RESULTS: rows from docs/benchmark.md}}

Cost and time per full package review: {{COST}} with Gemini Flash-Lite ({{CALLS}} model calls, {{SECONDS}} s on the free tier's rate limit; seconds when replayed).

### Challenges we ran into
- Quotes that look right but are not: a model can copy a sentence and change one number. Verification checks the numbers inside the quote, not just the wording.
- Scanned bids with no text layer: totals read from a page image are read a second time and must agree.
- Lead times written as "30-32 to 52-56 wks after approved submittals; 42 wks ARO": the parser keeps every option and the forecast spans them, instead of silently picking one.
- A delivery forecast that cried wolf on equipment approved months ago. The simulation now starts the factory clock at the real approval date.

### Accomplishments that we're proud of
- The bid-leveling rules reproduce the independently written answer key exactly (every total, all 54 scope statuses, 28 prices, 8 plugs and every flag).
- No invented prices, by construction.
- When a bidder's own arithmetic could change which bid wins, Plumb does not pick: it hands the recommendation to a person with the question to send the bidder.

### What we learned
In procurement, "not sure, ask this person this question" is a better answer than a confident guess. Designing every output around evidence and handoff made the agents both more useful and easier to test.

### What's next
- Learn review times and lead times from a company's own history instead of industry ranges.
- More equipment categories and more bid formats from real projects.
- Let Amber subscribe to changes: re-run delivery risk whenever a submittal status or schedule date moves.

## Built with
python, mcp, fastapi, gemini, numpy, pdfplumber, pypdfium2, openpyxl, rapidfuzz, pydantic, typer
