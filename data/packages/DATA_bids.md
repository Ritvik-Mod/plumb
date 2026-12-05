# Bid, RFQ and schedule data

This file covers the procurement documents in `data/packages/<pkg>/` (RFQ, bids, equipment schedule) and the
ground-truth files that score them. `manifest.yaml` is the single source of truth. Every price, exclusion, lead
time, validity and required date in the documents comes from it, and both scripts stop with an error if a
document would disagree with it.

| Package | Purpose | RFQ | Bids | Schedule |
|---|---|---|---|---|
| `alpha` (BP-26-01, 480 V LV switchgear) | development | `rfq/BP-26-01_RFQ_LV_Switchgear.pdf` | 6 (A-F) | `schedule/Equipment_Schedule_Alpha.xlsx`, `schedule/Schedule_Activities_Alpha.csv` |
| `beta` (BP-26-07, distribution switchboards) | **holdout** | `rfq/BP-26-07_RFQ_Switchboards.pdf` | 4 (P-S) | `schedule/Equipment_Schedule_Beta.xlsx`, `schedule/Schedule_Activities_Beta.csv` |

Beta is the holdout. Do not open its bids or truth file while developing prompts or code. Use it only for the
final evaluation. Beta uses different vendors, a different country style (India, GST, A4) and different layouts,
so it tests generalisation rather than memorisation.

## Regenerate

```bash
uv run python scripts/make_bids.py        # RFQs, bids, truth/bids_truth.yaml (prints a leveled ranking)
uv run python scripts/make_schedules.py   # equipment schedules + activity exports (prints delivery float)
```

Both scripts are deterministic. Seeds are fixed. PDF dates and IDs are pinned through `SOURCE_DATE_EPOCH`. The
xlsx zip entry times and `modified` property are pinned. Re-running gives byte-identical files. Each run also
checks its own output:

- PDFs open and text-extract.
- Scanned PDFs have no text layer.
- The `.eml` parses with Python's `email` module.
- The xlsx files open with openpyxl.
- Every flagged sentence is found verbatim at its recorded location.

## How the documents were built

**RFQs** (reportlab) each contain:

- an invitation letter;
- a scope of work, Item 1..N in manifest S-order;
- "work by others" (unloading, rigging and setting by the Electrical Contractor; Owner travel for witness tests);
- bid form instructions (itemise every item, or write "Included" or "Excluded");
- requested 90-day validity;
- required-on-job dates and order-by date;
- a blank bid form (Attachment B / Annexure-B).

**Bids** are written the way each vendor would write them:

- Each bid has its own letterhead, layout and wording.
- No bid ever uses the S-ids. Bidders describe scope in their own words and their own item order.
- Exclusions are not always where you would look. Several sit in fine print on page 2 or 3, in a remarks cell, or
  in a terms sheet.
- Most bids carry realistic boilerplate (liability caps, cancellation, storage, force majeure) so an extractor
  has to tell boilerplate from real scope gaps.

| Bidder | File | Format |
|---|---|---|
| A Ridgeline Power Systems | `A_Ridgeline_Proposal.pdf` | formal 3-page letter, itemised price table, clarifications/exclusions and T&C excerpt on p.3 |
| B Halverson Electric Supply | `B_Halverson_Quote.eml` | RFC 822 email reply; quote and notes in the plain-text body, quoted RFQ email below |
| C Meridian Switchgear Co. | `C_Meridian_Quote.pdf` | dense ERP-style quotation, 2 pages; exclusions in the numbered notes on p.2 |
| D Cobalt Electrical Distributors | `D_Cobalt_Proposal.pdf` | proposal with base bid and two alternates; stated total does not equal the line items (a Rev. 1 note shows Item 6 was revised) |
| E Trident Power Solutions | `E_Trident_Quote_SCANNED.pdf` | typed lump-sum quote, signed, stamped "RECEIVED", scanned; image only |
| F Bluegrass Electrical Supply | `F_Bluegrass_Bid_Form.xlsx` | the RFQ bid form filled in; two items left blank (silent) |
| P / Q / R / S (beta) | see `beta/bids/` | PDF offer letter, vendor quotation workbook, PDF table quote, scanned quote |

**Scanned bids:**

1. Each scanned bid is first drawn as a normal reportlab PDF.
2. That PDF is rendered at 150 dpi with pypdfium2.
3. The page is aged with Pillow: paper tone, uneven lighting, scanner-lid shadow, noise and dust, a slight blur,
   about 0.6 to 0.7 degrees of rotation and a small offset.
4. The result is saved as a JPEG-in-PDF. There is no text layer, so OCR or a vision model is needed.

**Other formats:**

- The `.eml` is `text/plain`, 7-bit, with lines of 78 characters or fewer.
- The xlsx files hold values only, not formulas, so `data_only=True` reads exactly what a person sees.

## Truth files: `data/packages/<pkg>/truth/bids_truth.yaml`

`scripts/make_bids.py` computes these from the manifest and the rendered documents. Do not edit them by hand.

**Package level** (all of these are top-level keys in the file):

- package metadata, `as_of` (2026-12-05) and `planned_award`;
- `leveling_policy`;
- `scope_items`, which holds each bidder's explicit price per scope item, the median and the plugs applied;
- `ranking`;
- for alpha: `manifest_ranking_hint` and `recommended_award`;
- for beta: two alternative rankings, `ranking_if_line_item_sums_govern` and `ranking_incl_qualification_adders`.

**Per bidder** (`bidders.<id>`):

| Field | Meaning |
|---|---|
| `base_total_stated` | total as written in the bid |
| `line_items_by_scope_id`, `line_items_sum` | itemised prices mapped to S-ids (0 = included at no separate charge); lump-sum bids have none |
| `arithmetic_discrepancy` | stated total vs line-item sum, where they differ |
| `scope_status` | per S-id: `priced`, `included_no_separate_charge`, `included_in_lump_sum`, `excluded`, `silent` |
| `excluded_scope_ids`, `silent_scope_ids` | scope gaps to plug |
| `qualifications`, `qualification_adders` | spec deviations; priced compliance adders are kept out of the leveled total |
| `alternates` | voluntary alternates, `included_in_base: false` |
| `lead_time` | `weeks_low`, `weeks_high`, `basis` (`ARO`, `after_approved_submittals`, `unspecified`), submittal turnaround |
| `validity` | days, `expiry_date` (bid date + days), `shorter_than_requested`, `expires_before_planned_award` |
| `escalation_clause` | `present` + text |
| `payment_terms`, `freight_terms`, `warranty` | as stated |
| `plugs` | per excluded or silent S-id: median of the other bidders' explicit nonzero prices (null if none exist) |
| `leveled_total` | `base_total_stated` + plugs; `leveled_total_on_line_item_sum` is also given where the arithmetic does not tie |
| `schedule_check` | forecast ship window vs required-on-job date for the first lineup |

`schedule_check` makes these assumptions:

- The PO is placed at the planned award.
- Submittal turnaround is as the bidder stated, plus a 2-week Engineer review.
- ARO lead times already include submittals. An `unspecified` basis is treated as after approval.
- Transit time is ignored.

**Plugs and leveled totals:**

- Lump-sum bidders contribute no explicit prices to the medians.
- Work the RFQ assigns to others is not plugged.
- Alternates are not plugged.

**`exclusion_qualification_sentences`** lists every flagged sentence as literal text. Each entry has `bidder`,
`type`, `scope_id`, `note`, `file` and `location`.

Location formats:

- PDF: `page` (1-based).
- `.eml`: `body_line` or `body_lines`, counted in the decoded `text/plain` body.
- xlsx: `cell`, written as `'Sheet'!A1`.
- Scanned PDFs: the page of the source before rasterising, marked "scanned image; no text layer".

Sentence types are defined in the file (`sentence_types`).

Score recall on:

- `scope_exclusion`
- `technical_qualification`
- `commercial_qualification`
- `by_others`
- `alternate`

The `clarification` and `boilerplate` entries are there so that extracting them is not counted as a false positive.

## Schedules

**`Equipment_Schedule_<pkg>.xlsx`** has one row per long-lead item. Its columns are:

- tag, description and category;
- spec section and bid package;
- vendor and PO number;
- PO date and planned order date;
- quoted lead time;
- submittal status and status date;
- ROJ date;
- linked schedule activity id and name, install start, ROJ milestone id;
- notes.

Alpha also has a "Read Me" sheet. Beta uses its own column names and `dd-mmm-yyyy` dates, like a different
contractor's tracker.

The open package's equipment is still unawarded: blank vendor, planned order date = `planned_award`.

**`Schedule_Activities_<pkg>.csv`** is a P6-style export. Its columns are:

- `activity_id` and `activity_name`;
- `start` and `finish`;
- `predecessors` (`; `-separated, finish-to-start);
- `equipment_tag` and `wbs`;
- `original_duration_days`;
- `total_float_days`;
- `constraint`;
- `activity_status`.

Dates come from a critical path calculation with these rules:

- 5-day work week, no holidays.
- Finish-to-start links with zero lag.
- Delivery milestones carry "Start On or After" constraints equal to the required-on-job date.
- Key milestones carry "Finish On or Before" constraints.

Float is in working days. The data date is 2026-12-05.

Delivery float in alpha:

| Item | Delivery float (working days) |
|---|---|
| SWGR-1A | 14 |
| SWGR-1B | 17 |
| MVS-1 | 40 |
| TX-1A | 61 |
| TX-1B | 29 |
| GEN-1..4 | 44 |
| UPS-1A | 95 |
| CH-1..3 | 173 |
| BD-1 | 54 |

## What is fictional

Everything that names a party is fictional:

- the projects, owners and contractors;
- vendors, manufacturers and brands ("Varden Electric", "Corvane Power Products");
- people, street addresses, quote and PO numbers.

Contact details are fake too:

- US phone numbers use the 555-01xx range.
- Indian numbers use 555 01xx in the same way.
- Every email and web address ends in `.example`.

Standards and industry terms are real and are used the way real bids use them:

- UL 891 / 1558, IEEE C37.20.7 / C37.13, NETA ATS;
- IEEMA price variation, FOB, Net 30, GST.

The specification sections in `<pkg>/spec/` and any submittals are produced separately. These scripts do not
build them.

| Role | Name (fictional) |
|---|---|
| Alpha GC / buyer | Stonebridge Builders, Columbus OH; Erin Castellano, Senior Buyer |
| Alpha bidders | Ridgeline Power Systems (Jonathan Pruitt), Halverson Electric Supply (Dale Kowalczyk), Meridian Switchgear Co. (R. Okafor), Cobalt Electrical Distributors (Sarah Whitcomb), Trident Power Solutions (Frank DeLuca), Bluegrass Electrical Supply (Corey Ashworth) |
| Alpha other vendors (schedule) | Cardinal Medium Voltage, Harbor Point Transformer Co., Buckeye Standby Power, Lumen Critical Power Systems, Polar Ridge Mechanical Equipment |
| Beta GC / buyer | Sahyadri Constructors Pvt. Ltd., Pune; Aditi Kulkarni |
| Beta bidders | Konkan Electricals, Vector Switchgear Works, Deccan Power Products, Ironbridge Electric |

## Details added beyond the manifest

The manifest does not specify the following. They were chosen to be plausible and are recorded in the truth or
schedule files where they matter:

- Bid dates, quote numbers, signatories and bidders' submittal turnaround (weeks after PO).
- Payment, freight and warranty wording where the manifest gives only a summary. In beta, every commercial term
  except price, lead time and validity is added.
- A few extra fine-print terms with schedule impact:
  - Meridian: lead time confirmed at order entry; force majeure that covers supplier allocation.
  - Cobalt: a Rev. 1 note on Item 6.
- Schedule activities, durations and logic.
- Milestone deadlines other than Data Hall 1 energisation (2028-03-01): Data Hall 2 energised, ready for service,
  substantial completion, and all beta milestones.
- Submittal statuses and the TX-1B and BD-1 planned order dates.
- Beta's other long-lead rows (transformers, generators, UPS).

## Caveats

- PDF metadata reads Producer "ReportLab PDF Library". The scanned files read "Scan to PDF".
- Beta's ranking depends on which total governs: the stated total, the line-item sum, or the stated total plus a
  priced compliance adder. The truth file records all three.
- Plugs use a simple, documented rule: the median of other bidders' prices. An estimator might plug differently.
  Silent items should still go back to the bidder as clarification questions rather than be assumed included.
