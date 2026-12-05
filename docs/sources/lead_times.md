# Equipment lead times: public reference ranges

Compiled 2026-12-05 for long-lead electrical and mechanical equipment on US data-center projects. Every figure below was found on the linked page and is quoted word for word. The machine-readable copy is `src/plumb/data/lead_time_refs.yaml`; the lead-time forecaster reads its `ranges`.

## How to read these ranges

- **One row = one figure from one source.** Nothing here is averaged or estimated. Where a source gives one value (an average or a chart point), low and high are the same number. A few rows pair two numbers from the same source and say so: *span* rows, and McKinsey rows that pair Exhibit 1's best case with the maximum stated in the text.
- **Check the basis before comparing rows.** Sources start and stop the clock in different places:
  - *weeks from order* or *ARO* (after receipt of order): Terrapin's electrical figures, Wood Mackenzie.
  - *released PO with approved submittals to shipment*: Terrapin's chiller and CRAH figures.
  - *release to manufacturing*: the Schneider Electric (Square D / ASCO) guide. Drawing approval comes before it and shipping after it.
  - *not stated*: most other sources.
  For a need-by date, add submittal review (see below) in front of a "from order" figure, and freight, setting and startup after it. Terrapin adds 2–6 weeks for submittal and approval, and 10–14 weeks after a chiller ships for setting, piping, startup and commissioning.
- **Used vs. other figures.** The forecaster uses only the "used" table of each category, treating the median low and median high as P10 and P90. "Other figures" were also checked but are one-sided ("exceeds 52 weeks"), superseded, from a weak source, or for a different size or type. A missing bound stays blank; it is never filled in.
- **Kind.** *range*: the source states both ends. *span*: shortest and longest rows of one source's table (rows listed in the scope). *point*: one typical value. *average*: a reported mean. A trailing + means the source wrote an open upper end ("60-plus", "150+").
- **Unit conversions.** Months were converted only where the source used months or years: weeks = months × 4.345 (years × 12 first), rounded to one decimal, so 12 months = 52.1, 18 months = 78.2, 2 years = 104.3, 3 years = 156.4, 4 years = 208.6 and 5 years = 260.7 weeks. The quote keeps the original words.
- **As of.** The period the figure describes. A quarter or a year is shown as its last month (Q2 2025 = 2025-06); with no stated period, the publication month.
- **Quality.** *strong*: government report, benchmarking data product, manufacturer schedule, McKinsey buyer interviews. *moderate*: contractor, consultant or distributor trackers, and trade-press quotes from developers. *weak*: vendor marketing, a recruiting blog, conference-panel remarks, or a figure far from every other source.
- **Thin categories.** Switchboards, busway, panelboards and MCCs rest on one manufacturer's guide; LV switchgear on two single values; unit substation transformers on two proxy figures that do not name the transformer type. Their bands are narrower than the market really is.
- **Shelf life.** Lead times move quarter to quarter. The Schneider guide is replaced every month (this is the November 2026 edition) and the Terrapin pages are updated in place. Factory slot reservations can take 8–16 weeks off (Terrapin).
- **Quotes.** At most 25 words. " | " separates adjacent table cells or chart labels. Chart values were read from the chart's data (Linesight's Infogram) or from the rendered image (McKinsey Exhibit 1, Wood Mackenzie executive summary page 5, the ASCO page of the Schneider guide).

## Summary

| Category | Status | Used figures | Sources used |
|---|---|---|---|
| LV switchgear (`lv_switchgear`) | ok | 2 | Linesight, Schneider Electric (Square D) |
| MV switchgear (`mv_switchgear`) | ok | 8 | Construction Dive, Linesight, McKinsey & Company, Schneider Electric (Square D), Skanska USA, Terrapin Construction Group, Turtle, Wood Mackenzie (with American Clean Power) |
| Switchboards (`switchboard`) | ok | 1 | Schneider Electric (Square D) |
| Unit substation transformers (`unit_substation_transformer`) | ok | 2 | Linesight, McKinsey & Company |
| Pad-mount transformers (`pad_mount_transformer`) | ok | 6 | Linesight, McKinsey & Company, Skanska USA, Terrapin Construction Group, Turtle, Wood Mackenzie (with American Clean Power) |
| Power / substation transformers (`power_transformer`) | ok | 6 | Terrapin Construction Group, U.S. Department of Energy, Wood Mackenzie (with American Clean Power) |
| Standby diesel generators, data-center size (`generator`) | ok | 5 | Global Power Supply, Linesight, Terrapin Construction Group |
| UPS (`ups`) | ok | 3 | Linesight, Terrapin Construction Group |
| Chillers (`chiller`) | ok | 5 | Linesight, Terrapin Construction Group |
| Busway (`busway`) | ok | 2 | Schneider Electric (Square D) |
| Automatic transfer switches (`ats`) | ok | 3 | Global Power Supply, Schneider Electric (ASCO), Terrapin Construction Group |
| Panelboards (`panelboard`) | ok | 2 | Schneider Electric (Square D) |
| CRAH units (`crah`) | ok | 2 | Linesight, Terrapin Construction Group |
| CRAC units (`crac`) | no_public_source | 0 | none |
| Motor control centers (`mcc`, extra) | ok | 1 | Schneider Electric (Square D) |

## LV switchgear (`lv_switchgear`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 50 | average | 2026-11 | made-to-order average lead time; based on release to manufacturing | Square D LVDO (low-voltage drawout switchgear), made-to-order sections A, B, C and D (all 50 weeks) | strong | [Schneider Electric (Square D): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “LVDO Made to Stock Made to Order - Avg LT \| A N/A 50 Weeks” (checked: PDF table text, page with Switchboards/LVDO; the guide is overwritten every month) |
| 40 | point | 2026-03 | not stated | LVS (Low Voltage Switchgear) 3,200-4,000 A, Americas; Q1 2026 value marked (e) estimated | moderate | [Linesight: Industry trends and supply chain dynamics 2026: Americas - Supply chain](https://insights.linesight.com/cmi-2026-june/industry-trends-and-supply-chain-dynamics-2026-americas/supply-chain) (2026-06) | “LVS 3,200 - 4,000A \| Q1 2026 (e) \| 40 \| Lead time in weeks” (checked: chart data of the embedded Infogram 'Supply Chain - 2026 H1 - Lead time - Americas' (https://e.infogram.com/_/kCdHhYzhD8lomMmF1Zdw)) |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 35+ (no upper figure) | 2026-03 | LV switchgear, North America, reported by hyperscaler and colocation buyers | one-sided: only the best case is labelled; median and worst are not printed | [McKinsey & Company: The \$7 trillion data center build-out: How industrials can capture their share](https://www.mckinsey.com/industries/technology-media-and-telecommunications/our-insights/the-7-trillion-dollar-data-center-build-out-how-industrials-can-capture-their-share) (2026-03-27) | “Reported lead times for selected data center power equipment in North America, weeks \| Low-voltage (LV) switchgear \| ▼ 35” (checked: read from the Exhibit 1 image) |
| 52+ (no upper figure) | 2026-11 | medium- and low-voltage switchgear | one-sided (exceeds 52 weeks) | [Skanska USA: Fall 2026 Construction Market Trends - Supply chain](https://interactive.usa.skanska.com/fall-2026-construction-market-trends/supply-chain) (2026-11-10) | “Lead times for electrical gear increased over the past quarter, specifically for medium- and low-voltage switchgear, which now exceed 52 weeks.” |
| 45 | 2026-11 | Square D LVDO OEM semi-assembled (A8, B8) | semi-assembled kits for OEM panel builders, not complete lineups | [Schneider Electric (Square D): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “LVDO Made to Stock Made to Order - Avg LT \| OEM Semi-Assembled (A8, B8) N/A 45 Weeks” |

Notes: LV switchgear here means UL 1558 low-voltage drawout gear (the 480 V main and distribution lineups); UL 891 switchboards are under switchboard. Schneider describes LVDO as its low-voltage drawout switchgear (se.com blog, 2022-11-03). Linesight says standardized LV and MV switchgear, UPS, STS and PDUs are 'trending towards the low-30-week to 40-week range by 2026' (no exact figure, so not listed). Only two two-sided figures exist, both single values, so the published spread is understated. Drivers: data-center demand for engineered-to-order gear; Skanska expects electrical gear prices to rise more than 10 percent in 2026 on strong demand and metal prices.

## MV switchgear (`mv_switchgear`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 52–80 | range | 2026-11 | weeks from order; ranges from 2026 manufacturer slot reservations and TCG procurement data | standard MV switchgear (5-27 kV metal-enclosed and metal-clad) | moderate | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Standard medium-voltage switchgear lead times in 2026 run 52 to 80 weeks depending on manufacturer, voltage class, and configuration.” (checked: page says 'Updated November 2026' (dateModified 2026-11-06)) |
| 42 | point | 2026-03 | not stated | MVS (Medium Voltage Switchgear) 1,000-2,000 A, Americas; Q1 2026 value marked (e) estimated | moderate | [Linesight: Industry trends and supply chain dynamics 2026: Americas - Supply chain](https://insights.linesight.com/cmi-2026-june/industry-trends-and-supply-chain-dynamics-2026-americas/supply-chain) (2026-06) | “MVS 1,000 - 2,000A \| Q1 2026 (e) \| 42 \| Lead time in weeks” (checked: chart data of the embedded Infogram (https://e.infogram.com/_/kCdHhYzhD8lomMmF1Zdw)) |
| 44 | average | 2025-06 | weeks ARO (chart axis 'Weeks ARO') | utility T&D 'Switchgear' class, voltage not specified; Q2 2025 (chart label 44.4, Q1 2025 47.0) | strong | [Wood Mackenzie (with American Clean Power): Making the connection: Meeting the electric T&D supply chain challenge - Executive Summary](https://www.powermag.com/wp-content/uploads/2026/01/making-the-connection-executive-summary-september-2025.pdf) (2025-09) | “all recorded steady increases in Q2, while switchgear edged down to an average of 44 weeks.” (checked: PDF page 5 commentary and chart (Source: Wood Mackenzie Supply Chain's Lead Time Benchmarking Product)) |
| 20–50 | range | 2026-11 | made-to-order average lead time; based on release to manufacturing | Square D SureSeT MV metal-clad switchgear | strong | [Schneider Electric (Square D): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “Medium Voltage System Made to Order - Avg LT \| PSMVE \| SURESET 20 - 50 Weeks” |
| 40–60+ | range | 2026-04 | not stated | MV switchgear for data centers (developer: Hut 8 director of EPC) | moderate | [Construction Dive: What's stalling data center projects? Public opposition and power access lead delays.](https://www.constructiondive.com/news/data-center-project-cancellations-power-public-pushback/818157/) (2026-04-22) | “Switchgear, transformers and generators are all running extended lead times, with medium voltage switchgear often at 40 to 60-plus weeks” |
| 54–80 | range | 2026-03 | engineered-to-order lead times (exhibit footnote); low = 'Best' in Exhibit 1, high = 'can now reach' in the text | MV switchgear, North America, reported by hyperscaler and colocation buyers | strong | [McKinsey & Company: The \$7 trillion data center build-out: How industrials can capture their share](https://www.mckinsey.com/industries/technology-media-and-telecommunications/our-insights/the-7-trillion-dollar-data-center-build-out-how-industrials-can-capture-their-share) (2026-03-27) | “Lead times in North America for critical equipment such as medium-voltage switchgear and transformers can now reach 80 weeks and 50 weeks, respectively” and “Reported lead times for selected data center power equipment in North America, weeks \| MV switchgear \| ▼ 54” (checked: text checked in the live page; low end read from the Exhibit 1 image) |
| 60–100 | range | 2026-08 | not stated | switchgear, voltage class not stated (same sentence covers pad-mounted transformers) | moderate | [Skanska USA: Summer 2026 Construction Market Trends](https://interactive.usa.skanska.com/2026-summer-construction-market-trends/page-3) (2026-08-11) | “Switchgear and pad-mounted, liquid-filled transformers are currently running between 60–100 weeks.” |
| 52–78 | range | 2026-07 | not stated | distribution-class switchgear for AI-density data centers (distributor's view) | moderate | [Turtle: The electrical infrastructure gap: What AI data center density demands from every project team](https://www.turtle.com/news-and-insights/the-electrical-infrastructure-gap-what-ai-data-center-density-demands-from-every-project-team/) (2026-07-14) | “For AI-density configurations, switchgear and transformers typically carry lead times of 52 to 78 weeks for distribution-class units.” |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 52+ (no upper figure) | 2026-11 | medium- and low-voltage switchgear | one-sided (exceeds 52 weeks); Skanska's latest report, consistent with its summer 60-100 weeks | [Skanska USA: Fall 2026 Construction Market Trends - Supply chain](https://interactive.usa.skanska.com/fall-2026-construction-market-trends/supply-chain) (2026-11-10) | “Lead times for electrical gear increased over the past quarter, specifically for medium- and low-voltage switchgear, which now exceed 52 weeks.” |
| 96–120 | 2026-11 | customized or 38 kV / 69 kV switchgear | outside typical data-center MV scope (customized or 38/69 kV) | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Customized or 38 kV / 69 kV applications can stretch to 96 to 120 weeks.” |
| 15–25 | 2026-11 | Square D HVL and HVL/cc (MV load-interrupter switch gear) | load-interrupter switches, not the breaker lineups that set data-center schedules | [Schneider Electric (Square D): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “Medium Voltage System Made to Order - Avg LT \| PSMVP \| HVL 15 - 25 Weeks \| HVLCC 15 - 25 Weeks” |
| 40+ (no upper figure) | 2026-11 | Square D engineered MV products listed as CBGS0 (40), GHA (> 40) and MCLD (> 40) | one-sided (> 40 weeks); product codes are not defined in the guide | [Schneider Electric (Square D): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “PSMVE \| CBGS0 40 Weeks \| GHA > 40 Weeks \| MCLD > 40 Weeks” |
| 52–78 | 2026-03 | MV switchgear, standard commercial/industrial | weak: estimating-software vendor blog with no data basis; region not stated | [Electronate: Switchgear Lead Times in 2026: What Every Estimator Must Build Into Their Bid](https://electronate.app/blog/switchgear-lead-times-2026-data-center-boom) (2026-03-20) | “Medium-voltage switchgear (standard commercial/industrial): 52–78 weeks” |
| 104.3–156.4 | 2026-03 | MV switchgear, data-center specification | weak and vague ('approaching'); 2-3 years converted as 24-36 months x 4.345 | [Electronate: Switchgear Lead Times in 2026: What Every Estimator Must Build Into Their Bid](https://electronate.app/blog/switchgear-lead-times-2026-data-center-boom) (2026-03-20) | “Medium-voltage switchgear (data center specification): Approaching 2–3 years at peak demand manufacturers” |
| 52–65 | 2026-06 | MV switchgear on data-center work | weak: recruiting-firm blog; the same table gives large generators 12-20 weeks, far below every other source | [iRecruit: How Data Center Construction Project Managers Manage Equipment Lead Times](https://www.irecruit.co/insights/how-data-center-construction-project-managers-manage-equipment-lead-times) (2026-06-21) | “In 2026, medium-voltage switchgear is taking 52 to 65 weeks from order to delivery” |
| 52.1–78.2 | 2026-10 | switchgear (voltage class not stated), data-center panel in Dallas | conference-panel remark; 12-18 months converted x 4.345 | [Bisnow: AI Boom Keeps Data Center Supply Chains Stretched To The Breaking Point](https://www.bisnow.com/news/national/data-center-development/ai-boom-keeps-data-center-supply-chains-stretched-to-the-breaking-point) (2026-10-25) | “routinely carry lead times of 12 to 18 months, panelists said, as do switchgear, uninterruptible power supply, or UPS, systems” |
| 156.4–260.7 | 2026-06 | power transformers and switchgear (one statement) | for switchgear this is 2-5x every other source and gives no basis; 3-5 years converted as 36-60 months x 4.345 | [RSM US: No end in sight: How the data center boom is reshaping the industrial ecosystem](https://rsmus.com/insights/industries/manufacturing/data-center-boom-reshaping-industrial-ecosystem.html) (2026-06-26) | “power transformers and switchgear facing lead times of three to five years” |

Notes: Bases differ: Terrapin = weeks from order; Wood Mackenzie = weeks ARO for utility T&D switchgear; Schneider = release to manufacturing (drawing approval before it, shipping after it); the rest do not say. Terrapin's table: 5/15 kV metal-enclosed 52-72, 15/27 kV metal-clad 60-80, 38 kV 78-104 weeks; it calls 2026 MV lead times 'roughly 2.5x pre-pandemic' and says slot reservations in preconstruction can take 8-16 weeks off. Wood Mackenzie's opinion piece (2025-10-15) repeats the 44-week Q2 2025 average. Drivers named by the sources: data-center and BESS load growth, grid modernization, electrification and reshoring (Terrapin); tariffs (Wood Mackenzie); demand and metal prices (Skanska).

## Switchboards (`switchboard`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 18–34 | span | 2026-11 | made-to-order average lead time; based on release to manufacturing | Square D switchboards, made-to-order classes A4 18, A 20, B 22, C 27, D 29, F 34 weeks | strong | [Schneider Electric (Square D): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “Switchboards Made to Stock Made to Order - Avg LT \| A4 N/A 18 Weeks \| F N/A 34 Weeks” |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 52 | 2026-03 | standard LV switchboards with MCCB incomers | weak: estimating-software vendor blog with no data basis; region not stated (re-quoted by Giga Energy, 2026-08-13) | [Electronate: Switchgear Lead Times in 2026: What Every Estimator Must Build Into Their Bid](https://electronate.app/blog/switchgear-lead-times-2026-data-center-boom) (2026-03-20) | “Standard switchboards (LV, MCCB incomers): 52 weeks from major OEMs” |
| 84+ (no upper figure) | 2026-03 | power-circuit-breaker switchboards (ACB incomers) | one-sided (84+) and weak source | [Electronate: Switchgear Lead Times in 2026: What Every Estimator Must Build Into Their Bid](https://electronate.app/blog/switchgear-lead-times-2026-data-center-boom) (2026-03-20) | “Power circuit breaker switchboards (ACB incomers, large commercial/industrial): 84+ weeks” |

Notes: Thin evidence: one manufacturer publishes switchboard lead times. Its figures run from release to manufacturing, so add drawing approval and shipping. Contractor-side figures (Electronate's 52 and 84+ weeks) are much longer but come from a weak source.

## Unit substation transformers (`unit_substation_transformer`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 52 | point | 2026-03 | not stated | MV Tx (Medium Voltage Transformers) 2,000-3,000 kVA, Americas; construction type not stated, also listed under pad_mount_transformer | moderate | [Linesight: Industry trends and supply chain dynamics 2026: Americas - Supply chain](https://insights.linesight.com/cmi-2026-june/industry-trends-and-supply-chain-dynamics-2026-americas/supply-chain) (2026-06) | “MV Tx 2,000 - 3,000kVA \| Q1 2026 (e) \| 52 \| Lead time in weeks” (checked: chart data of the embedded Infogram (https://e.infogram.com/_/kCdHhYzhD8lomMmF1Zdw)) |
| 39–50 | range | 2026-03 | catalog lead times (exhibit footnote); low = 'Best' in Exhibit 1, high = 'can now reach' in the text | 3-phase medium-voltage transformer, North America, buyer-reported; construction type not stated, also listed under pad_mount_transformer | strong | [McKinsey & Company: The \$7 trillion data center build-out: How industrials can capture their share](https://www.mckinsey.com/industries/technology-media-and-telecommunications/our-insights/the-7-trillion-dollar-data-center-build-out-how-industrials-can-capture-their-share) (2026-03-27) | “Lead times in North America for critical equipment such as medium-voltage switchgear and transformers can now reach 80 weeks and 50 weeks, respectively” and “Reported lead times for selected data center power equipment in North America, weeks \| 3-phase medium-voltage (MV) transformer \| ▼ 39” (checked: text checked in the live page; low end read from the Exhibit 1 image) |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 50+ (no upper figure) | 2026-01 | dry-type transformers, build-to-order | vendor marketing; upper end not numeric ('well over a year'); the same page offers 10-12 week custom builds | [ELSCO Transformers: Average Lead Times of Dry Type Transformers in 2026](https://elscotransformers.com/blog/average-lead-times-of-dry-type-transformers/) (2026-01-13) | “the build to order option can come with long lead times, ranging from 50 weeks to well over a year” |
| 20–32 | 2026-11 | dry-type 0-2 MVA, 480 V to 208 V | low-voltage distribution transformers, not MV unit substations | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Dry-type 0–2 MVA (480 V to 208 V) \| 20–32 weeks \| Indoor installation typical” |

Notes: No public source reports lead times for 'unit substation transformers' by that name. Both ranges are three-phase MV transformer figures of data-center size that do not say whether the unit is a pad-mount or a unit-substation design, so treat them as proxies. Terrapin's 'substation' rows (5-50 MVA) are primary-substation class and sit under power_transformer. Drivers: grain-oriented electrical steel (GOES) and copper supply (Terrapin calls domestic GOES 'the underlying constraint'); Wood Mackenzie reported electrical steel prices up more than 20% in recent months (2025-10).

## Pad-mount transformers (`pad_mount_transformer`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 40–65 | range | 2026-11 | weeks from order | pad-mount distribution transformers up to 5 MVA (15 kV / 12.5 kV to 480 V) | moderate | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Pad-mount distribution transformers (up to 5 MVA): 40 to 65 weeks.” |
| 60–85 | range | 2026-11 | not stated | pad-mounted, liquid-filled transformers | moderate | [Skanska USA: Fall 2026 Construction Market Trends - Supply chain](https://interactive.usa.skanska.com/fall-2026-construction-market-trends/supply-chain) (2026-11-10) | “Lead times for pad-mounted, liquid-filled transformers currently run between 60–85 weeks.” |
| 46.4 | average | 2025-06 | weeks ARO (chart axis 'Weeks ARO') | pad-mount three-phase transformers (utility market), Q2 2025; Q1 2025 was 30.0 | strong | [Wood Mackenzie (with American Clean Power): Making the connection: Meeting the electric T&D supply chain challenge - Executive Summary](https://www.powermag.com/wp-content/uploads/2026/01/making-the-connection-executive-summary-september-2025.pdf) (2025-09) | “Pad Mount 3 Phase Transformers \| 2025 Q1 \| 30.0 \| 2025 Q2 \| 46.4 \| +16.4 \| Weeks ARO” (checked: read from the bar labels of the PDF page 5 chart (rendered and checked)) |
| 52–78 | range | 2026-07 | not stated | distribution-class transformers for AI-density data centers (distributor's view) | moderate | [Turtle: The electrical infrastructure gap: What AI data center density demands from every project team](https://www.turtle.com/news-and-insights/the-electrical-infrastructure-gap-what-ai-data-center-density-demands-from-every-project-team/) (2026-07-14) | “For AI-density configurations, switchgear and transformers typically carry lead times of 52 to 78 weeks for distribution-class units.” |
| 52 | point | 2026-03 | not stated | MV Tx 2,000-3,000 kVA, Americas; construction type not stated, also listed under unit_substation_transformer | moderate | [Linesight: Industry trends and supply chain dynamics 2026: Americas - Supply chain](https://insights.linesight.com/cmi-2026-june/industry-trends-and-supply-chain-dynamics-2026-americas/supply-chain) (2026-06) | “MV Tx 2,000 - 3,000kVA \| Q1 2026 (e) \| 52 \| Lead time in weeks” (checked: chart data of the embedded Infogram (https://e.infogram.com/_/kCdHhYzhD8lomMmF1Zdw)) |
| 39–50 | range | 2026-03 | catalog lead times (exhibit footnote); low = 'Best' in Exhibit 1, high = 'can now reach' in the text | 3-phase medium-voltage transformer, North America, buyer-reported; construction type not stated, also listed under unit_substation_transformer | strong | [McKinsey & Company: The \$7 trillion data center build-out: How industrials can capture their share](https://www.mckinsey.com/industries/technology-media-and-telecommunications/our-insights/the-7-trillion-dollar-data-center-build-out-how-industrials-can-capture-their-share) (2026-03-27) | “Lead times in North America for critical equipment such as medium-voltage switchgear and transformers can now reach 80 weeks and 50 weeks, respectively” and “Reported lead times for selected data center power equipment in North America, weeks \| 3-phase medium-voltage (MV) transformer \| ▼ 39” (checked: text checked in the live page; low end read from the Exhibit 1 image) |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 40+ (no upper figure) | 2026-08 | three-phase pad-mount transformers for data centers | one-sided (40-plus); transformer vendor's blog | [Giga Energy: The constraints that cause lead time delays for data centers](https://www.gigaenergy.com/blog/lead-time-delays-for-data-centers) (2026-08-13) | “The number I hear over and over is 40-plus weeks for the three-phase padmount transformers data center projects actually need.” |
| 30 | 2025-06 | distribution transformers, all classes | blends single-phase pole-mount units with the three-phase units data centers buy (Giga Energy makes this point); Wood Mackenzie's own Q2 2025 chart shows 46.4 weeks for 3-phase pad-mount | [Congressional Research Service: Electricity Distribution Transformers: Supply, Tariffs, and Policy Options (R48933)](https://www.everycrsreport.com/files/2026-04-23_R48933_e69524fc8f52951a242ed35c91713fade25fe8ac.html) (2026-04-23) | “an industry consultancy estimated that wait times for distribution transformers had decreased to 30 weeks by the second quarter of 2025.” |
| 52.1–104.3 | 2024-12 | distribution transformers, 2024 (the most recent year of DOE's data) | superseded: describes 2024; 2025-2026 figures above are lower. One to two years converted as 12-24 months x 4.345 | [U.S. Department of Energy: Transcript: Distribution Transformer Convening Webinar (March 5, 2026)](https://www.energy.gov/sites/default/files/2026-03/Distribution-Transformer-Convening-Webinar-Transcript.pdf) (2026-03) | “skyrocketed from three to six months in 2019 to an alarming one to two years or even longer in 2024” |
| 60–100 | 2026-08 | pad-mounted, liquid-filled transformers (same sentence covers switchgear) | superseded by Skanska's fall 2026 report (60-85 weeks) | [Skanska USA: Summer 2026 Construction Market Trends](https://interactive.usa.skanska.com/2026-summer-construction-market-trends/page-3) (2026-08-11) | “Switchgear and pad-mounted, liquid-filled transformers are currently running between 60–100 weeks.” |
| 60+ (no upper figure) | 2026-06 | pad-mount transformers on data-center work | one-sided (60+) and weak source (recruiting-firm blog) | [iRecruit: How Data Center Construction Project Managers Manage Equipment Lead Times](https://www.irecruit.co/insights/how-data-center-construction-project-managers-manage-equipment-lead-times) (2026-06-21) | “Transformers (Pad-mount) \| 60+ weeks \| Utility yard/pad completion” |

Notes: Wood Mackenzie's Q2 2025 chart (weeks ARO): 3-phase pad-mount rose 30.0 to 46.4 in one quarter, 1-phase pad-mount 19.9 to 24.0. DOE's 2019 baseline for distribution transformers was three to six months, and a manufacturer on the DOE webinar (March 2026) said distribution-transformer lead times 'have normalized over the last several months' (no number). Drivers: GOES and copper supply, reliance on imports, tariffs, and utility plus data-center demand.

## Power / substation transformers (`power_transformer`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 128 | average | 2025-06 | weeks ARO (chart axis 'Weeks ARO') | power transformers (utility market), Q2 2025; Q1 2025 was 138.4 | strong | [Wood Mackenzie (with American Clean Power): Making the connection: Meeting the electric T&D supply chain challenge - Executive Summary](https://www.powermag.com/wp-content/uploads/2026/01/making-the-connection-executive-summary-september-2025.pdf) (2025-09) | “Power transformer lead times eased in Q2 falling by 10 weeks to an average of 128 weeks.” |
| 104.3–156.4 | range | 2025-09 | not stated | power transformers and GSUs; 2 to 3 years converted as 24-36 months x 4.345 | strong | [Wood Mackenzie (with American Clean Power): Making the connection: Meeting the electric T&D supply chain challenge - Executive Summary](https://www.powermag.com/wp-content/uploads/2026/01/making-the-connection-executive-summary-september-2025.pdf) (2025-09) | “Power transformer and GSUs are seeing sustained lead times of 2 to 3 years.” |
| 65–95 | range | 2026-11 | weeks from order | substation transformers 5-25 MVA | moderate | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Substation 5–25 MVA \| 65–95 weeks \| Outdoor; lead times stretched dramatically since 2021” |
| 85–110 | range | 2026-11 | weeks from order | substation transformers 25-50 MVA | moderate | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Substation 25–50 MVA \| 85–110 weeks \| Domestic US manufacturers fully booked through 2027” |
| 100–150+ | range | 2026-11 | weeks from order | GSU or auto-transformers above 50 MVA | moderate | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Large generator step-up (GSU) or auto-transformers above 50 MVA: 100 to 150+ weeks.” |
| 156.4–208.6 | range | 2024-12 | not stated | large transformers for substations and generators; three to four years converted as 36-48 months x 4.345 | strong | [U.S. Department of Energy: Transcript: Distribution Transformer Convening Webinar (March 5, 2026)](https://www.energy.gov/sites/default/files/2026-03/Distribution-Transformer-Convening-Webinar-Transcript.pdf) (2026-03) | “Large transformers for substations and generators have lead times growing from three to as much as four years.” (checked: DOE speaker in the transcript; the preceding sentence dates the data to 2024) |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 143 | 2025-06 | generation step-up transformers (GSUs), Q2 2025 (chart label 143.4; Q1 2025 147.7) | GSU subtype (generation plants), not substation transformers | [Wood Mackenzie (with American Clean Power): Making the connection: Meeting the electric T&D supply chain challenge - Executive Summary](https://www.powermag.com/wp-content/uploads/2026/01/making-the-connection-executive-summary-september-2025.pdf) (2025-09) | “Generation step up transformers (GSUs) recorded a slight decline quarter over quarter in Q2 easing to 143 weeks on average” |
| 160+ (no upper figure) | 2026-03 | generator step-up transformers (Wood Mackenzie analyst quoted by Reuters) | one-sided (surpassed 160 weeks) and GSU subtype | [Reuters (via ColoradoBiz): US power companies face long waits for transformers amid data center surge](https://coloradobiz.com/us-power-companies-transformer-waits-data-center-demand/) (2026-07-09) | “Generator step-up transformer lead times surpassed 160 weeks by the first quarter of 2026, compared with an average of 143 weeks in 2024” |
| 156.4+ (no upper figure) | 2026-07 | large substation transformers (one utility CEO, Roseville Electric) | one-sided (more than 3 years = 36 months x 4.345) and a single utility's experience | [Reuters (via ColoradoBiz): US power companies face long waits for transformers amid data center surge](https://coloradobiz.com/us-power-companies-transformer-waits-data-center-demand/) (2026-07-09) | “with large transformers for substations taking more than 3 years to arrive” |
| up to 208.6 | 2026-05 | some high-capacity transformers (PwC analyst) | one-sided (up to four years = 48 months x 4.345); also reported by pv magazine USA the same day | [Reuters (via Kitco News): US power transformer buyers scramble for imports, factory slots](https://www.kitco.com/news/off-the-wire/2026-05-11/us-power-transformer-buyers-scramble-imports-factory-slots) (2026-05-11) | “Queues for transformers are stretching up to four years for some high-capacity units” |
| 156.4–260.7 | 2026-06 | power transformers and switchgear (one statement) | no basis given and the same sentence's switchgear figure is an outlier; 3-5 years converted as 36-60 months x 4.345 | [RSM US: No end in sight: How the data center boom is reshaping the industrial ecosystem](https://rsmus.com/insights/industries/manufacturing/data-center-boom-reshaping-industrial-ecosystem.html) (2026-06-26) | “power transformers and switchgear facing lead times of three to five years” |
| up to 156.4 | 2026-10 | transformers (type not stated), data-center panel in Dallas | one-sided (up to three years = 36 months x 4.345) conference-panel remark | [Bisnow: AI Boom Keeps Data Center Supply Chains Stretched To The Breaking Point](https://www.bisnow.com/news/national/data-center-development/ai-boom-keeps-data-center-supply-chains-stretched-to-the-breaking-point) (2026-10-25) | “panelists citing lead times of up to three years for equipment required on virtually every large-scale project” |
| 128+ (no upper figure) | 2026-07 | large power transformers (distributor's view) | one-sided (128 weeks or longer); matches Wood Mackenzie's 128-week average | [Turtle: The electrical infrastructure gap: What AI data center density demands from every project team](https://www.turtle.com/news-and-insights/the-electrical-infrastructure-gap-what-ai-data-center-density-demands-from-every-project-team/) (2026-07-14) | “Large power transformers run 128 weeks or longer, depending on the manufacturer and configuration.” |

Notes: Mostly utility-scale data. Terrapin's FAQ sums up substation-class transformers (5-50 MVA) as 75-110 weeks while its table shows 65-95 (5-25 MVA) and 85-110 (25-50 MVA); the table rows are used. Reuters (2026-07-09) also cites Wood Mackenzie: high-voltage breakers 125 weeks in H2 2025 vs 77 in 2023. Drivers: GOES and copper supply, dependence on imports, tariffs, data-center and renewable demand; Terrapin does not expect 'meaningful normalization before 2028'.

## Standby diesel generators, data-center size (`generator`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 50–78 | range | 2026-11 | from order to delivery | diesel generators 1,500-3,000 kW | moderate | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Diesel generators in the 1,500 to 3,000 kW range are running 50 to 78 weeks from order to delivery in 2026.” |
| 90–110 | range | 2026-11 | from order to delivery | diesel generators 3,000 to 4,000+ kW | moderate | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Larger units (3,000 to 4,000+ kW) can stretch to 90 to 110 weeks.” |
| 70 | point | 2026-03 | not stated | diesel generators 2,000-3,000 kW, Americas; Q1 2026 value marked (e) estimated | moderate | [Linesight: Industry trends and supply chain dynamics 2026: Americas - Supply chain](https://insights.linesight.com/cmi-2026-june/industry-trends-and-supply-chain-dynamics-2026-americas/supply-chain) (2026-06) | “Gens. 2,000 - 3,000kW \| Q1 2026 (e) \| 70 \| Lead time in weeks” (checked: chart data of the embedded Infogram (https://e.infogram.com/_/kCdHhYzhD8lomMmF1Zdw)) |
| 110 | point | 2026-03 | not stated | diesel generators above 3,000 kW, Americas; Q1 2026 value marked (e) estimated | moderate | [Linesight: Industry trends and supply chain dynamics 2026: Americas - Supply chain](https://insights.linesight.com/cmi-2026-june/industry-trends-and-supply-chain-dynamics-2026-americas/supply-chain) (2026-06) | “Gens. > 3,000kW \| Q1 2026 (e) \| 110 \| Lead time in weeks” (checked: chart data of the embedded Infogram (https://e.infogram.com/_/kCdHhYzhD8lomMmF1Zdw)) |
| 52–70 | range | 2026-05 | not stated ('what buyers should expect today when ordering a new generator') | standby diesel generators 1,250-3,250 kW (Cummins, MTU, Kohler and others) | moderate | [Global Power Supply: Generator Lead Times in 2026](https://www.globalpwr.com/blog/generator-lead-times-in-2026/) (2026-05-11) | “1250 kW – 3250 kW Standby Diesel Generators: 52 to 70 weeks” |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 100+ (no upper figure) | 2026-11 | large data-center generators, 2 MW and up | one-sided (exceed 100 weeks) | [Skanska USA: Fall 2026 Construction Market Trends - Market analysis](https://interactive.usa.skanska.com/fall-2026-construction-market-trends/market-analysis) (2026-11-10) | “Lead times for large data center generators (2MW+) exceed 100 weeks” |
| 20–42 | 2026-11 | generators 250 kW up to 2 MW | mostly below data-center unit sizes (hyperscale standby units are about 2 MW and up) | [Skanska USA: Fall 2026 Construction Market Trends - Supply chain](https://interactive.usa.skanska.com/fall-2026-construction-market-trends/supply-chain) (2026-11-10) | “Lead times are 20–42 weeks for 250kw up to 2MW, though they vary depending on the manufacturer and specifications.” |
| 32–48 | 2026-11 | diesel 500-1,000 kW (Terrapin labels it 'Standard data center / commercial size') | below hyperscale unit sizes; use for small or enterprise sites | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Diesel 500–1,000 kW \| 32–48 weeks \| Standard data center / commercial size” |
| 12–39 | 2026-05 | standby diesel generators 750-1,000 kW | below data-center unit sizes | [Global Power Supply: Generator Lead Times in 2026](https://www.globalpwr.com/blog/generator-lead-times-in-2026/) (2026-05-11) | “750 kW – 1000 kW Standby Diesel Generators: 12 to 39 weeks” |
| 72–96 | 2026-06 | generators (size not stated) | no size or basis given; the same paragraph puts switchgear at 3-5 years, an outlier | [RSM US: No end in sight: How the data center boom is reshaping the industrial ecosystem](https://rsmus.com/insights/industries/manufacturing/data-center-boom-reshaping-industrial-ecosystem.html) (2026-06-26) | “The lead time is 72 to 96 weeks for generators” |
| 52.1+ (no upper figure) | 2026-10 | backup generators, data-center panel in Dallas | one-sided (more than a year = 12 months x 4.345) conference-panel remark | [Bisnow: AI Boom Keeps Data Center Supply Chains Stretched To The Breaking Point](https://www.bisnow.com/news/national/data-center-development/ai-boom-keeps-data-center-supply-chains-stretched-to-the-breaking-point) (2026-10-25) | “backup generators can take more than a year to procure” |
| 12–20 | 2026-06 | large/custom generators | recruiting-firm blog; 3-9x shorter than every other 2026 source | [iRecruit: How Data Center Construction Project Managers Manage Equipment Lead Times](https://www.irecruit.co/insights/how-data-center-construction-project-managers-manage-equipment-lead-times) (2026-06-21) | “Generators (Large/Custom) \| 12–20 weeks \| Concrete pad/fuel piping” |

Notes: Data-center scope = standby diesel units of about 1.25 MW and up; smaller sizes are in other_figures. Terrapin's table: 1,500-2,000 kW 50-66, 2,500-3,500 kW 62-82, 3,500-4,500 kW 90-110 weeks. Linesight forecasts 68 weeks for 2-3 MW units in Q2-Q4 2026; its >3 MW series went 60 (Q1 2024), 90 (Q1 2025), 105 (Q4 2025), 110 (Q1 2026). Skanska: 2 MW+ demand is 'filling manufacturer capacity for the next 36 months', and large units 'that once required 20-30 weeks now commonly exceed 100 weeks'. Drivers: hyperscale demand, engine and alternator constraints (Global Power Supply), a few dominant makers (Caterpillar, Cummins, MTU, Kohler).

## UPS (`ups`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 30–48 | range | 2026-11 | weeks from order | static UPS 500-1,500 kVA | moderate | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Static UPS systems in the 500 to 1,500 kVA range: 30 to 48 weeks.” |
| 40–60 | range | 2026-11 | weeks from order | modular UPS 2,000+ kVA | moderate | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Larger 2,000+ kVA modular UPS: 40 to 60 weeks.” |
| 36 | point | 2026-03 | not stated | UPS 1,000-1,600 kW, Americas; Q1 2026 value marked (e) estimated | moderate | [Linesight: Industry trends and supply chain dynamics 2026: Americas - Supply chain](https://insights.linesight.com/cmi-2026-june/industry-trends-and-supply-chain-dynamics-2026-americas/supply-chain) (2026-06) | “UPS 1,000 - 1,600kW \| Q1 2026 (e) \| 36 \| Lead time in weeks” (checked: chart data of the embedded Infogram (https://e.infogram.com/_/kCdHhYzhD8lomMmF1Zdw)) |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 18+ (no upper figure) | 2026-03 | UPS, North America, reported by hyperscaler and colocation buyers | one-sided: only the best case is labelled | [McKinsey & Company: The \$7 trillion data center build-out: How industrials can capture their share](https://www.mckinsey.com/industries/technology-media-and-telecommunications/our-insights/the-7-trillion-dollar-data-center-build-out-how-industrials-can-capture-their-share) (2026-03-27) | “Reported lead times for selected data center power equipment in North America, weeks \| Uninterruptible power supply (UPS) \| ▼ 18” (checked: read from the Exhibit 1 image) |
| 20–32 | 2026-11 | static UPS 100-500 kVA | below data-center module sizes | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Static UPS 100–500 kVA \| 20–32 weeks \| Commercial standard” |
| 60–80 | 2026-11 | rotary UPS and diesel rotary UPS (DRUPS) | different technology from static UPS; upper end open (80+) | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Rotary UPS and diesel rotary UPS (DRUPS): 60 to 80+ weeks.” |
| 52.1–78.2 | 2026-10 | UPS systems, data-center panel in Dallas | conference-panel remark; 12-18 months converted x 4.345 | [Bisnow: AI Boom Keeps Data Center Supply Chains Stretched To The Breaking Point](https://www.bisnow.com/news/national/data-center-development/ai-boom-keeps-data-center-supply-chains-stretched-to-the-breaking-point) (2026-10-25) | “routinely carry lead times of 12 to 18 months, panelists said, as do switchgear, uninterruptible power supply, or UPS, systems” |
| 20–40 | 2026-06 | UPS systems on data-center work | recruiting-firm blog whose generator figure is far off every other source | [iRecruit: How Data Center Construction Project Managers Manage Equipment Lead Times](https://www.irecruit.co/insights/how-data-center-construction-project-managers-manage-equipment-lead-times) (2026-06-21) | “UPS Systems \| 20–40 weeks \| Battery room enclosure” |

Notes: Terrapin: UPS lead times 'have improved modestly from 2024 peaks', and smaller specialty makers can sometimes ship 6-10 weeks sooner. Linesight's UPS series: 34 weeks (2024) to 36 (2025-2026); related gear in Q1 2026 (e): STS >1,800 A 32, PDU 500 kW 32, batteries 1,000-1,600 kW 28 weeks.

## Chillers (`chiller`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 24–40 | range | 2026-11 | weeks from released purchase order (with approved submittals) to shipment | air-cooled screw and magnetic-bearing data-center chiller frames | moderate | [Terrapin Construction Group: Data Center Chiller Cost and Lead Times in 2026](https://terrapincg.com/news/data-center-chiller-cost-lead-times-2026) (2026-11-08) | “In late 2026, packaged air-cooled chillers ship in 16 to 30 weeks, air-cooled screw and magnetic-bearing data center frames in 24 to 40 weeks” |
| 36–52 | range | 2026-11 | weeks from released purchase order (with approved submittals) to shipment | air-cooled centrifugal chillers (high-temperature AI frames, 1,000+ tons) | moderate | [Terrapin Construction Group: Data Center Chiller Cost and Lead Times in 2026](https://terrapincg.com/news/data-center-chiller-cost-lead-times-2026) (2026-11-08) | “air-cooled centrifugal units in 36 to 52 weeks” |
| 30–56+ | range | 2026-11 | weeks from released purchase order (with approved submittals) to shipment | water-cooled centrifugal chillers, 1,000 tons and up | moderate | [Terrapin Construction Group: Data Center Chiller Cost and Lead Times in 2026](https://terrapincg.com/news/data-center-chiller-cost-lead-times-2026) (2026-11-08) | “water-cooled centrifugal chillers of 1,000 tons and up in 30 to 56+ weeks” |
| 43 | point | 2026-03 | not stated | ACC (air-cooled chiller) 1,200-1,400 kW, Americas; Q1 2026 value marked (e) estimated | moderate | [Linesight: Industry trends and supply chain dynamics 2026: Americas - Supply chain](https://insights.linesight.com/cmi-2026-june/industry-trends-and-supply-chain-dynamics-2026-americas/supply-chain) (2026-06) | “ACC 1,200 - 1,400kW \| Q1 2026 (e) \| 43 \| Lead time in weeks” (checked: chart data of the embedded Infogram (https://e.infogram.com/_/kCdHhYzhD8lomMmF1Zdw)) |
| 34 | point | 2026-03 | not stated | WCC (water-cooled chiller) 2,700-3,000 kW, Americas; Q1 2026 value marked (e) estimated | moderate | [Linesight: Industry trends and supply chain dynamics 2026: Americas - Supply chain](https://insights.linesight.com/cmi-2026-june/industry-trends-and-supply-chain-dynamics-2026-americas/supply-chain) (2026-06) | “WCC 2,700 - 3,000kW \| Q1 2026 (e) \| 34 \| Lead time in weeks” (checked: chart data of the embedded Infogram (https://e.infogram.com/_/kCdHhYzhD8lomMmF1Zdw)) |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 16–30 | 2026-11 | packaged air-cooled scroll chillers under 300 tons | below data-center plant sizes | [Terrapin Construction Group: Data Center Chiller Cost and Lead Times in 2026](https://terrapincg.com/news/data-center-chiller-cost-lead-times-2026) (2026-11-08) | “Packaged air-cooled scroll \| Under 300 tons \| 16 to 30” |
| 43–69 | 2025-12 | major chillers at the 2024-2025 peak (Terrapin's comparison bar; '10 to 16 months') | historical peak, not current | [Terrapin Construction Group: Data Center Chiller Cost and Lead Times in 2026](https://terrapincg.com/news/data-center-chiller-cost-lead-times-2026) (2026-11-08) | “2024 to 2025 peak, major chillers \| For comparison \| 43 to 69” |
| 30–52 | 2026-11 | HVAC equipment in general | not chiller-specific | [Skanska USA: Fall 2026 Construction Market Trends - Supply chain](https://interactive.usa.skanska.com/fall-2026-construction-market-trends/supply-chain) (2026-11-10) | “Lead times for HVAC equipment have stabilized between 30–52 weeks, depending on the type and manufacturer.” |
| 52.1–78.2 | 2026-10 | chillers and other cooling components, data-center panel in Dallas | conference-panel remark; 12-18 months converted x 4.345 | [Bisnow: AI Boom Keeps Data Center Supply Chains Stretched To The Breaking Point](https://www.bisnow.com/news/national/data-center-development/ai-boom-keeps-data-center-supply-chains-stretched-to-the-breaking-point) (2026-10-25) | “Chillers and other cooling system components routinely carry lead times of 12 to 18 months, panelists said” |
| 16–24 | 2026-06 | centrifugal chillers on data-center work | recruiting-firm blog whose generator figure is far off every other source | [iRecruit: How Data Center Construction Project Managers Manage Equipment Lead Times](https://www.irecruit.co/insights/how-data-center-construction-project-managers-manage-equipment-lead-times) (2026-06-21) | “Chillers (Centrifugal) \| 16–24 weeks \| Mechanical yard/piping rough-in” |

Notes: Terrapin's figures run from a released PO with approved submittals to shipment: add submittal time before and, per Terrapin, 10-14 weeks for setting, piping, startup and commissioning after. Terrapin cites JLL's 2026 outlook for a U.S. average of about 35 weeks; that number was not found on JLL's public pages, so it is not listed. Terrapin also reports relief from production slots released by stalled or canceled data-center projects after the 2026 midterms, mostly for standard air-cooled frames.

## Busway (`busway`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 24 | average | 2026-11 | made-to-order average lead time; based on release to manufacturing | Square D I-Line II busway | strong | [Schneider Electric (Square D): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “Busway Made to Order - Avg LT \| I-Line II 24 Weeks” |
| 40 | average | 2026-11 | made-to-order average lead time; based on release to manufacturing | Square D busway plug-in units | strong | [Schneider Electric (Square D): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “Busway Made to Order - Avg LT \| I-Line II 24 Weeks \| Plug In Units 40 Weeks” |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 30+ (no upper figure) | 2026-03 | busway, North America, reported by hyperscaler and colocation buyers | one-sided: only the best case is labelled | [McKinsey & Company: The \$7 trillion data center build-out: How industrials can capture their share](https://www.mckinsey.com/industries/technology-media-and-telecommunications/our-insights/the-7-trillion-dollar-data-center-build-out-how-industrials-can-capture-their-share) (2026-03-27) | “Reported lead times for selected data center power equipment in North America, weeks \| Busway \| ▼ 30” (checked: read from the Exhibit 1 image) |
| 20–36 | 2026-03 | busway/busduct systems | weak: estimating-software vendor blog with no data basis; region not stated | [Electronate: Switchgear Lead Times in 2026: What Every Estimator Must Build Into Their Bid](https://electronate.app/blog/switchgear-lead-times-2026-data-center-boom) (2026-03-20) | “Busway/busduct systems: 20–36 weeks depending on rating and manufacturer” |

Notes: Thin evidence: both usable figures come from one manufacturer and run from release to manufacturing. McKinsey's buyers report 30 weeks as the best case for data-center busway, above Schneider's 24-week figure for the busway itself, so expect the market to run longer than the Schneider numbers.

## Automatic transfer switches (`ats`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 24–40 | range | 2026-11 | weeks from order | automatic transfer switches, by size and configuration | moderate | [Terrapin Construction Group: Switchgear, Transformer, and Generator Lead Times in 2026](https://terrapincg.com/news/switchgear-transformer-generator-lead-times-2026) (2026-06-10) | “Automatic transfer switches (ATS) \| 24–40 weeks \| By size and configuration” |
| 14–32 | span | 2026-11 | weeks (guide: made-to-order lead times are based on release to manufacturing) | ASCO G frame (1600-4000 A): standard transfer switch 14, bypass-isolation 18, service-entrance/manual 32 weeks | strong | [Schneider Electric (ASCO): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “Transfer Switch \| G (1600A - 4000A) \| 14 Weeks \| Service Entrance Transfer Switch & Manual Transfer Switch \| G (1600A - 4000A) \| 32 Weeks” (checked: ASCO page of the PDF rendered and read (its text layer is out of order)) |
| 14–31 | span | 2026-05 | not stated | ATS 800-4000 A: 800-1600 A 14, 2000 A 20, 3000 A 23, 4000 A 31 weeks | moderate | [Global Power Supply: Generator Lead Times in 2026](https://www.globalpwr.com/blog/generator-lead-times-in-2026/) (2026-05-11) | “800A – 1600A: 14 weeks \| 2000A: 20 weeks \| 3000A: 23 weeks \| 4000A: 31 weeks” |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 32–50 | 2026-11 | ASCO power control systems (paralleling/transfer switchgear): low voltage 32, medium voltage 50 | paralleling switchgear, not transfer switches | [Schneider Electric (ASCO): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “Power Control Systems \| Low Voltage \| 32 Weeks \| Medium Voltage \| 50 Weeks” |

Notes: Smaller frames ship faster (ASCO 30-1200 A: 6-24 weeks; Global Power Supply 250-600 A: 7-10 weeks). Global Power Supply keeps 250-4000 A units in stock, so distributor stock can beat factory lead times.

## Panelboards (`panelboard`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 14–17 | span | 2026-11 | made-to-order average lead time; based on release to manufacturing | Square D I-Line power panelboards: box ahead P1-P3 14, P4 15, combo P7 16, fully assembled P6 17 weeks | strong | [Schneider Electric (Square D): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “Power Panelboards (I-Line) \| Box Ahead (P1, P2, P3) N/A 14 Weeks \| Fully Assembled (P6) N/A 17 Weeks” |
| 4–20 | span | 2026-11 | made-to-order average lead time; based on release to manufacturing | Square D NQ/NF lighting panelboards, classes L1 4, L2 7, L4 10, L5 11, L6 13, L7 20 weeks | strong | [Schneider Electric (Square D): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “Lighting Panelboards (NQ/NF) \| L1 N/A 4 Weeks \| L7 N/A 20 Weeks” |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 28–48 | 2026-03 | standard panelboards (residential/light commercial), branded product | weak: estimating-software vendor blog with no data basis; region not stated | [Electronate: Switchgear Lead Times in 2026: What Every Estimator Must Build Into Their Bid](https://electronate.app/blog/switchgear-lead-times-2026-data-center-boom) (2026-03-20) | “Standard panelboards (residential/light commercial): 28–48 weeks for branded product; some tier-2 manufacturers at 16–24 weeks” |
| 16–24 | 2026-03 | standard panelboards, tier-2 manufacturers | weak: estimating-software vendor blog with no data basis; region not stated | [Electronate: Switchgear Lead Times in 2026: What Every Estimator Must Build Into Their Bid](https://electronate.app/blog/switchgear-lead-times-2026-data-center-boom) (2026-03-20) | “Standard panelboards (residential/light commercial): 28–48 weeks for branded product; some tier-2 manufacturers at 16–24 weeks” |

Notes: Thin evidence: one manufacturer. Ready-to-install interiors, trims and boxes ship from stock; the made-to-order figures run from release to manufacturing.

## CRAH units (`crah`)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 11–20 | range | 2026-11 | weeks from released purchase order (with approved submittals) to shipment | CRAH and fan wall units (air-side white space cooling) | moderate | [Terrapin Construction Group: Data Center Chiller Cost and Lead Times in 2026](https://terrapincg.com/news/data-center-chiller-cost-lead-times-2026) (2026-11-08) | “CRAH and fan wall units \| Air-side white space cooling \| 11 to 20” |
| 24 | point | 2026-03 | not stated | CRAH units, US and Canada (chart row CRAH 100-150 kW: 24 weeks in Q1 2026 (e)) | moderate | [Linesight: Industry trends and supply chain dynamics 2026: Americas - Supply chain](https://insights.linesight.com/cmi-2026-june/industry-trends-and-supply-chain-dynamics-2026-americas/supply-chain) (2026-06) | “CRAH units remain comparatively more manageable at around 24 weeks from 2025 onward” |

Notes: CRAH = chilled-water computer-room air handler. Linesight's series: 20 weeks (Q1 2024) rising to 24 (2025 onward). Not interchangeable with CRAC (DX) units.

## CRAC units (`crac`)

**Status: no_public_source.**

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 12–18 | 2026-06 | AHUs/CRACs on data-center work | only source is a recruiting-firm blog whose same table gives large generators 12-20 weeks, contradicting every other source | [iRecruit: How Data Center Construction Project Managers Manage Equipment Lead Times](https://www.irecruit.co/insights/how-data-center-construction-project-managers-manage-equipment-lead-times) (2026-06-21) | “AHUs/CRACs \| 12–18 weeks \| Enclosure dry-in” |

Notes: No reliable public lead-time figure for CRAC (DX, compressor-based) units was found. CRAH figures are not a substitute without engineering judgement; ask the vendor.

## Motor control centers (`mcc`, extra)

**Used figures**

| Weeks | Kind | As of | Basis | Scope | Quality | Source | Quote |
|---|---|---|---|---|---|---|---|
| 6–27 | span | 2026-11 | made-to-order average lead time; based on release to manufacturing | Square D motor control centers, sizes B1 6 to H2 27 weeks (unit only 7-9 weeks) | strong | [Schneider Electric (Square D): Lead Time Guide - For November 2026 (Published 11/03/26)](https://download.schneider-electric.com/files?p_Doc_Ref=Monthly_Lead&p_enDocType=Brochure&p_File_Name=Monthly+Lead+Times.pdf) (2026-11-03) | “MCC Made to Order - Avg LT \| B1 6 Weeks \| H2 27 Weeks” |

**Other figures (checked, not used)**

| Weeks | As of | Scope | Why not used | Source | Quote |
|---|---|---|---|---|---|
| 26–40 | 2026-03 | standard motor control centres | weak: estimating-software vendor blog with no data basis; region not stated | [Electronate: Switchgear Lead Times in 2026: What Every Estimator Must Build Into Their Bid](https://electronate.app/blog/switchgear-lead-times-2026-data-center-boom) (2026-03-20) | “Motor Control Centres (standard): 26–40 weeks” |

Notes: Not in the requested list; included because plumb.agents.leadtime maps 'motor control center' and 'mcc' to this key.

## Submittal review durations

How long the owner's side takes to review a submittal is set in each project's Division 01 (Section 01 33 00), not in the AIA general conditions: AIA A201-2017 only asks for action per the approved submittal schedule or "with reasonable promptness", and counts calendar days unless the contract says otherwise. Weeks below are derived: working or business days ÷ 5, calendar days ÷ 7; days of unstated type are treated as calendar days.

| Days | Day type | Weeks | Kind | As of | Basis | Scope | Source | Quote |
|---|---|---|---|---|---|---|---|---|
| 30 | calendar | 4.3 | point | 2026-08 | Contracting Officer review, counted from the date of submission; bracketed default the specifier can change | US federal construction (USACE / NAVFAC / AFCEC guide specification) | [USACE / NAVFAC / AFCEC (Unified Facilities Guide Specifications, via WBDG): UFGS 01 33 00 Submittal Procedures (August 2026)](https://www.wbdg.org/FFC/DOD/UFGS/UFGS%2001%2033%2000.pdf) (2026-08) | “Contracting Officer review will be completed within [___] [30] calendar days after the date of submission.” |
| 15–20 | working | 3–4 | range | 2026-08 | minimum review period from receipt by the approving authority: QC manager approval 15, Contracting Officer approval 20 working days | Navy projects (UFGS tailoring) | [USACE / NAVFAC / AFCEC (Unified Facilities Guide Specifications, via WBDG): UFGS 01 33 00 Submittal Procedures (August 2026)](https://www.wbdg.org/FFC/DOD/UFGS/UFGS%2001%2033%2000.pdf) (2026-08) | “includes at least [15] [_____] working days for submittals for QC manager approval and [20] [_____] working days” |
| 30 | working | 6 | point | 2026-08 | specifier's note for the Contracting Officer review bracket | Navy projects expected to take 180 or more calendar days (data-center scale) | [USACE / NAVFAC / AFCEC (Unified Facilities Guide Specifications, via WBDG): UFGS 01 33 00 Submittal Procedures (August 2026)](https://www.wbdg.org/FFC/DOD/UFGS/UFGS%2001%2033%2000.pdf) (2026-08) | “NOTE: At bracket, use 30 working days for projects estimated to require 180 or more calendar days to construct.” |
| 10 | business | 2 | average | 2025-09 | contract-negotiated average review period (recommendation) | architect's construction contract administration column (AIA A201 itself sets no fixed number of days) | [AIA Community Hub (Construction Contract Administration; Gustavo A. Lima, AIA): According to Hoyle: The Submittal Process](https://communityhub.aia.org/blogs/gustavo-a-lima-aia/2025/09/26/according-to-hoyle-the-submittal-process) (2025-09-26) | “A popular period is a minimum of 10 business days on average.” |
| 14 | not stated (treated as calendar) | 2 | point | 2022-01 | minimum review time from the engineer's actual receipt, recommended specification language | engineer's review of contractor submittals (CSI blog by an EJCDC delegate) | [Construction Specifications Institute (blog by Kevin O'Beirne, PE, FCSI): Shop Drawings and Submittals \* Timeliness of Submittal Reviews](https://www.csiresources.org/blogs/kevin-obeirne-pe-fcsi-ccs-ccca-cdt1/2022/01/14/shop-drawings-and-submittals-timeliness-of-submitt) (2022-01-14) | “Allow not less than 14 days for Engineer’s review, starting on Engineer’s actual receipt of each Submittal.” |
| 28 | not stated (treated as calendar) | 4 | average | 2022-01 | observed average response time of many design teams (the author calls it too slow) | actual, not contractual, review times | [Construction Specifications Institute (blog by Kevin O'Beirne, PE, FCSI): Shop Drawings and Submittals \* Timeliness of Submittal Reviews](https://www.csiresources.org/blogs/kevin-obeirne-pe-fcsi-ccs-ccca-cdt1/2022/01/14/shop-drawings-and-submittals-timeliness-of-submitt) (2022-01-14) | “many design professional teams with an average response time of 28 days” |
| 15 | not stated (treated as calendar) | 2.1 | point | 2017-03 | initial review from the architect's or CM's receipt; resubmittals also 15 days | university owner's Division 01 standard (MasterSpec-style) | [Northwestern University Facilities: Design Guidelines 01 3300 Submittal Procedures (issued 03/29/2017)](https://northwestern.edu/facilities/docs/construction/design_guidelines/01_general_requirements/NU_01%203300%20-%20SUBMITTAL%20PROCEDURES.pdf) (2017-03-29) | “Initial Review: Allow 15 days for initial review of each submittal.” |
| 21 | not stated (treated as calendar) | 3 | point | 2017-03 | initial review when consultants, the owner or others review in sequence | university owner's Division 01 standard (MasterSpec-style) | [Northwestern University Facilities: Design Guidelines 01 3300 Submittal Procedures (issued 03/29/2017)](https://northwestern.edu/facilities/docs/construction/design_guidelines/01_general_requirements/NU_01%203300%20-%20SUBMITTAL%20PROCEDURES.pdf) (2017-03-29) | “Where sequential review of submittals by Architect's consultants, Owner, or other parties is indicated, allow 21 days for initial review of each submittal.” |
| 5 | working | 1 | point | 2024-08 | review and response time the contractor's schedule must allow | municipal public works (California city) | [City of San Bruno, CA: 01 33 00 Submittal Procedures (Rev. 08/2024)](https://www.sanbruno.ca.gov/DocumentCenter/View/829/01-33-00-Submittal-Procedures-PDF) (2024-08) | “5 working days for review and response of submittal while not impacting Contractor’s schedule.” |
| - | weeks | 2–6 | range | 2026-07 | submittal and approval time to add before fabrication lead times | commercial construction materials and equipment (contractor's planning allowance) | [Terrapin Construction Group: Commercial Construction Material Lead Times in 2026](https://terrapincg.com/news/commercial-construction-material-lead-times-2026) (2026-04-16) | “Add 2 to 6 weeks for submittal and approval on top of every fabrication figure below.” (checked: page updated 27 July 2026 (dateModified 2026-09-30)) |

Also checked, not used: 42 or more days (day type not stated), worst observed cases ('grossly excessive' per the author). [Construction Specifications Institute (blog by Kevin O'Beirne, PE, FCSI): Shop Drawings and Submittals \* Timeliness of Submittal Reviews](https://www.csiresources.org/blogs/kevin-obeirne-pe-fcsi-ccs-ccca-cdt1/2022/01/14/shop-drawings-and-submittals-timeliness-of-submitt) (2022-01-14) “42 or more days, average, to respond to contractors’ submittals”

Notes: AIA A201-2017 sets no fixed period: the Architect acts per the approved submittal schedule or 'with reasonable promptness', and a 'day' is a calendar day unless otherwise defined (sample A201 hosted at https://www.rochesternh.gov/sites/g/files/vyhlif9211/f/bids/att_3_a201_2017_sample.pdf). The number of days is set in Division 01 (Section 01 33 00). Resubmittals normally get the same period again (UFGS; Northwestern). Typical contractual values: 10-15 working days (2-3 weeks); federal long projects 30 calendar or 30 working days; observed averages run about 4 weeks.

## Price indices (FRED)

| Series | Name | Latest | Year earlier | Other recent values | Last updated |
|---|---|---|---|---|---|
| [PCU335313335313](https://fred.stlouisfed.org/series/PCU335313335313) | Producer Price Index by Industry: Switchgear and Switchboard Apparatus Manufacturing (Index Jun 1985=100, not seasonally adjusted, monthly) | 413.606 (2026-10) | 364.494 (2025-10) | 2024-10: 326.087, 2026-01: 376.630, 2026-06: 394.815, 2026-07: 397.287, 2026-08: 410.085, 2026-09: 412.180 | 2026-11-13 |
| [PCU335311335311](https://fred.stlouisfed.org/series/PCU335311335311) | Producer Price Index by Industry: Electric Power and Specialty Transformer Manufacturing (Index Jun 1981=100, not seasonally adjusted, monthly) | 483.910 (2026-10) | 458.356 (2025-10) | 2024-10: 432.642, 2026-01: 455.931, 2026-06: 456.602, 2026-07: 474.831, 2026-08: 478.291, 2026-09: 478.291 | 2026-11-13 |

Computed here from the values above, October 2025 to October 2026: PCU335313335313 +13.5%; PCU335311335311 +5.6%. Values were read from FRED's data pages on 2026-12-05. BLS revises PPI values four months after first release, so the latest months can still change.

## What the sources say drives these lead times

- **Demand.** Data-center load growth, plus BESS, grid modernization, electrification and reshoring (Terrapin); hyperscale and AI demand (Linesight, McKinsey).
- **Materials.** Grain-oriented electrical steel and copper for transformers (Terrapin, Reuters, Wood Mackenzie: electrical steel prices up more than 20% in recent months as of October 2025).
- **Trade and imports.** Tariffs (Wood Mackenzie, Skanska, CRS) and dependence on imported transformers (Reuters).
- **Factory capacity.** A handful of dominant makers (Terrapin names Caterpillar, Cummins, MTU, Kohler and Generac for generators); 2 MW+ generator demand is filling manufacturer capacity for the next 36 months (Skanska). Terrapin does not expect meaningful normalization before 2028.
- **Prices.** The switchgear PPI and transformer PPI above; Skanska expects electrical gear prices to rise more than 10 percent in 2026.
- **Relief.** Slot reservations in preconstruction (8–16 weeks, Terrapin) and production slots released by stalled or canceled data-center projects (Terrapin, chillers).

## Checked but not used

- [JLL press release, 2026-01-06](https://www.jll.com/en-us/newsroom/global-data-center-sector-to-nearly-double-to-200gw-amid-ai-infrastructure-boom): a global average equipment lead time of 33 weeks across all equipment; not category-specific or US-only. Terrapin's citation of JLL for a 35-week U.S. chiller average could not be found on JLL's public pages.
- [National Laboratory of the Rockies (formerly NREL), U.S. Distribution Transformer Demand Phase III, June 2026](https://docs.nlr.gov/docs/fy26osti/98519.pdf): 2025 distribution-transformer lead times "in the order of months to over a year"; too vague to use.
- Re-reports that would double-count: [Foley & Lardner, 2026-09-03](https://www.foley.com/insights/publications/2026/09/the-grids-bottleneck-isnt-just-money-its-materials/) (repeats Wood Mackenzie and Terrapin), the Wood Mackenzie opinion piece [Mind the gap, 2025-10-15](https://www.woodmac.com/news/opinion/mind-the-gap-tackling-supply-chain-challenges-in-the-electric-td-sector/) (same Q2 2025 data as the executive summary), [pv magazine USA, 2026-05-11](https://pv-magazine-usa.com/2026/05/11/u-s-transformer-market-faces-severe-supply-constraints-as-lead-times-extend-to-four-years/) (same PwC remark as Reuters), and the table in Giga Energy's post (repeats Wood Mackenzie and Electronate).
- Schneider Electric's [2022 blog post on semi-assembled LVDO switchgear](https://blog.se.com/infrastructure-and-grid/power-management-metering-monitoring-power-quality/2022/11/03/semi-assembled-switchgear-solutions-for-oems/) was used only to confirm that LVDO is Square D's UL 1558 low-voltage drawout switchgear.
