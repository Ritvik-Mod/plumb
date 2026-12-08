# Plumb demo video: narration

[0:00] This is Plumb: procurement specialists that show their work. It is our entry for Track 3, vertical agents that Amber can call on.

[0:09] On a data center job, the procurement team compares bids by hand, checks hundreds of submittal pages against the specification, and chases vendors for ship dates. One missed exclusion, or one late switchboard, costs weeks. Plumb does each of these jobs as a specialist, and every answer it gives can be checked in seconds.

[0:30] Here is a full review of a sample switchgear package: six bids in six formats, the specification, two submittals and the equipment schedule. Plumb recommends bidder A at $1,842,600, with a 9% chance of late delivery, and it explains why every alternative loses.

[0:52] The lowest bid on paper, bidder C at $1,688,900, levels to $1,788,150 once its exclusions are priced, and it is blocked anyway: its own submittal deviates from the specification on critical items, and its lead time cannot meet the need date. These conflicts only appear when the specialists' answers are checked against each other, which is the conductor's job.

[1:22] Paper totals against leveled totals. A missing scope item is priced at the median of what the other bidders quoted for it. Plumb never invents a price. If nobody quoted an item, it asks the estimator.

[1:35] Every number has a source button. Click one, and Plumb opens the page it came from, with the exact words highlighted. Code found that quote on the page, not the model. If the words or the numbers do not match, the answer gets low confidence and goes to a person.

[1:53] The submittal checker pulls the checkable requirements out of the specification, and marks each one: complies, deviates, missing, or needs review, citing both documents. Ratings and materials are compared by rules with units, so fifty kiloamps against sixty-five thousand amps is decided by code. Critical items need more confidence before they skip a person.

[2:18] Delivery risk is a simulation of submittal review, manufacturing and shipping, twenty thousand runs for each option. The forecast starts from the vendor's quote, and stretches the slow tail where published market ranges run longer. Here, the schedule's order date is too late. Plumb gives the order-by date that keeps an eighty percent chance of arriving on time.

[2:41] Plumb drafts 7 clarification messages, each citing the exact clause and page. Nothing is sent. A person approves each one, and it is saved as an email file.

[2:53] Amber calls all of this through MCP. Each specialist is a tool with structured JSON output and shared types: evidence, confidence, and a handoff that names the exact question for a person. Here, a client lists the tools and calls the lead-time forecaster.

[3:12] We measured Plumb against answer keys for two packages. The second package was held out while we wrote the prompts. On Alpha: 6 of 6 leveled totals exact, and 44% of specification deviations caught or sent to a person. A full package review costs about $0.00 with Gemini Flash-Lite.

[3:32] Plumb installs from a fresh clone in two minutes, and the sample packages run without an API key. Every answer shows its source. And when Plumb is not sure, it says so, and asks.
