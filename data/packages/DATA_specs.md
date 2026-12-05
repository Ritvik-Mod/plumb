# Specs, submittals and compliance ground truth

Sample data for the submittal-review agent: two project specifications, four vendor submittals and the
expected line-by-line verdicts. Everything agrees with `manifest.yaml` (the single source of truth).

| Path | Content |
|---|---|
| `alpha/spec/Section_26_23_00_Project_Alpha.pdf` | Project edition of UFGS 26 23 00 Low-Voltage Switchgear (19 pages) |
| `alpha/spec/project_edition_choices.md` | Every bracket decision (original options -> chosen), additions, renumbering |
| `beta/spec/Section_26_24_13_Project_Beta.pdf` | Project edition of UFGS 26 24 13 Switchboards (16 pages) |
| `beta/spec/project_edition_choices.md` | Same for beta |
| `alpha/submittals/A_Ridgeline_SWGR_Submittal.pdf` | Ridgeline, 10 pages - expected **Approved as Noted** |
| `alpha/submittals/C_Meridian_SWGR_Submittal.pdf` | Meridian, 7 pages - expected **Revise and Resubmit** |
| `beta/submittals/P_Konkan_SWBD_Submittal.pdf` | Konkan, 7 pages - expected **Approved** |
| `beta/submittals/Q_Vector_SWBD_Submittal.pdf` | Vector, 7 pages - expected **Revise and Resubmit** |
| `alpha/truth/compliance_gold.yaml` | 45 requirements x submittals A and C |
| `beta/truth/compliance_gold.yaml` | 28 requirements x submittals P and Q (holdout package) |
| `alpha/truth/labeling_sheet.csv` | 90 rows (45 x A, C) for two independent human labelers, verdict columns blank |

## Sources

- UFGS 26 23 00 *Low-Voltage Switchgear* and UFGS 26 24 13 *Switchboards*, Whole Building Design Guide
  (wbdg.org), public domain. Local copies: `data/specs/ufgs/`.
- Project values (ratings, bus material, arc rating, warranty, ...) from `manifest.yaml`.

## How the project editions were built (`scripts/make_project_specs.py`)

1. Guide text is extracted line by line; page footers, the guide's table of contents and every editor
   NOTE block (between asterisk lines) are dropped.
2. Every editor bracket `[...]` is resolved by an explicit rule (keep option(s) or fill a blank with a
   project value or "as indicated"). A bracket without a rule, or a rule that never fires, stops the
   build. All decisions are logged in `project_edition_choices.md`.
3. UFGS wording is otherwise verbatim; a handful of obvious typos are fixed (listed in the choices file).
   Paragraphs are renumbered and list items re-lettered after deletions; the reference list keeps only
   publications cited in the text.
4. Project additions (not UFGS text): definitions in 1.3 (Owner = "Government"/"Contracting Officer"),
   manufacturer's warranty in 1.7 (alpha 5 years, beta 3 years from substantial completion); alpha only:
   UL 1066 listing of breakers (2.2.3) and a meter on each main (2.2.8.1).
5. Rendered on Letter paper, 10 pt, with running header, title block and a regenerated table of contents.

## How the submittals and the gold were built (`scripts/make_submittals.py`)

- Each submittal is a vendor product-data package: transmittal or cover with submittal number and review
  stamps, ratings / data sheet, bill of material or feeder schedule, breaker and trip-unit schedule,
  construction features, accessories, quality and testing, spare parts, warranty, documentation status,
  notes and a front-elevation drawing. Four different layouts (US formal, US dense tabular, Indian GTP
  table, Indian per-board data sheets) and phrasings.
- Vendors never announce deviations. They appear as ordinary table values, a schedule note, a warranty
  sentence, or as silence:

| Sub. | Planted findings | Verdicts |
|---|---|---|
| A | O&M manuals "to be provided at time of shipment" (minor) | 44 COMPLIES, 1 DEVIATES |
| C | 50 kA SCCR, bracing, withstand and breakers (65 kA spec); aluminum tin-plated bus; arc-resistant Type 2 (2B spec); IR windows never mentioned (MISSING x2); ground fault on mains only (note under breaker schedule); 18-month warranty from shipment | 35 COMPLIES, 8 DEVIATES, 2 MISSING |
| P | none; SWBD-1 offered at 65 kA (exceeds 50 kA) | 28 COMPLIES |
| Q | aluminium bus; SWBD-1 42 kA (50 kA spec; SWBD-2 at 42 kA complies) | 26 COMPLIES, 2 DEVIATES |

- Gold requirement text is verbatim from the project edition (checked against the edited text) and its page
  is located in the rendered spec PDF. Each evidence phrase is registered when it is written into the
  submittal and located afterwards with pypdfium2 (table cells of one row are joined by single spaces).
  MISSING verdicts carry `evidence: null`. The review code is recomputed from the verdicts and checked
  against the manifest; verdict and review-code definitions are in each YAML file.

## What is fictional

All companies, people, street addresses, telephone numbers (555-01xx), web and e-mail domains (`.example`),
product and series names (RLV-4000, MLV-2, KSB-UL, VX-SB, ...), drawing, quote and certificate numbers.
Owners, contractors and projects are the fictional ones in the manifest. Cited standards (IEEE, UL, NEMA,
NFPA, ASTM, NEC) are real.

## Regenerate

```
uv run python scripts/make_project_specs.py
uv run python scripts/make_submittals.py
```

Both scripts are deterministic (no randomness; ReportLab invariant mode), so reruns produce byte-identical
PDFs and identical YAML/CSV. `make_submittals.py` stops with an error if any requirement text, evidence
phrase or review code fails verification.

## Notes

- Meridian's 18-month warranty matches bidder C's quote in the manifest; it is scored as a deviation from
  1.7 in addition to the five technical findings listed for C in the manifest.
- Beta uses 480Y/277 V at a Pune site because the manifest says so; both beta vendors state 50/60 Hz.
