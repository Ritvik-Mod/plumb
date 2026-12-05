# Project edition choices - Section 26 23 00 LOW-VOLTAGE SWITCHGEAR (Project Alpha - Data Hall 1 & 2)

Source: UFGS 26 23 00 guide specification (public domain, Whole Building Design Guide), `data/specs/ufgs/UFGS_26_23_00.pdf`.
Output: `data/packages/alpha/spec/Section_26_23_00_Project_Alpha.pdf`. Regenerate with `uv run python scripts/make_project_specs.py`.

How the edition was produced: editor NOTE blocks, the UFGS banner and page footers were removed; every bracket group was resolved by the rules in `scripts/make_project_specs.py` (top-down: options inside a deleted group are never evaluated); blanks were filled with the project values below or the option "as indicated"; paragraphs were renumbered and list items re-lettered after deletions; the reference list was reduced to the publications cited in the edited text. All other wording is the UFGS wording.

## Project values (from data/packages/manifest.yaml)

| Item | Value |
|---|---|
| voltage | 480Y/277 volts AC, three-phase, 4-wire |
| main_bus_continuous | 4000 amperes |
| short_circuit_rating | 65,000 rms symmetrical amperes |
| bus_withstand | 65,000 amperes symmetrical |
| ul_listed | UL listed and labeled as service entrance equipment |
| bus_material | copper with silver-plated contact surfaces |
| neutral_bus | 100 percent of the main bus |
| enclosure | NEMA ICS 6 Type 1 |
| arc_resistant | Type 2B, tested in accordance with IEEE C37.20.7 |
| breakers | drawout, electrically operated, low-voltage power circuit breakers (IEEE C37.13 / UL 1066) |
| ir_windows | infrared viewing windows required |
| ground_fault | ground fault protection on main and feeder breakers |
| metering | digital multi-function meter on each main |
| warranty | 5 years from substantial completion (project requirement added to 1.7) |

## Project additions (not in the UFGS text)

- **1.3**: For this project, "Government" and "Contracting Officer" mean the Owner, Alpha Data Campus LLC, acting through the Owner's Representative, and "Engineer" and "Designer of Record" mean the Owner's electrical engineer of record.
- **1.7**: Provide a written manufacturer's warranty for the switchgear assemblies, including all components and accessories furnished under this section, covering parts, labor, and travel for a period of 5 years from the date of substantial completion.
- **2.2.3**: Low-voltage power circuit breakers must be listed to UL 1066.
- **2.2.8.1**: Provide a digital multi-function meter on each main circuit breaker of each lineup.
- **1.1** (UL SOLUTIONS (UL)): UL 1066 (2012) UL Standard for Safety Low-Voltage AC and DC Power Circuit Breakers Used in Enclosures

## Edits outside the bracket choices

- Duplicate '[3][4]-wire' token in UFGS 2.2.1.a removed before resolution.
- Editorial: 'personal' -> 'personnel'.
- Editorial: 'site' -> 'sight'.
- Editorial: 'maintaina' -> 'maintain'.
- Editorial: stray quotation mark removed.
- Editorial: 'allowing' -> 'allow'.

## Bracket decisions (141)

Location is the governing UFGS paragraph (original numbering). Options are shown as written in the guide (nested brackets kept); `[n]` is the option index.

| # | Location (UFGS) | Original options | Chosen | Reason |
|---|---|---|---|---|
| 1 | 1.2 RELATED REQUIREMENTS | [0] and Section 25 05 11 CYBERSECURITY FOR FACILITY-RELATED CONTROL SYSTEMS | (deleted) | No Section 25 05 11 in this project manual. |
| 2 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 3 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 4 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 5 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 6 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 7 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 8 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 9 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 10 | 1.4 SUBMITTALS | [0] Request for Settings[; G, [_____]]<br>[1] Required Settings[; G, [_____]] | [1] "Required Settings[; G, [_____]]" | Protective device settings furnished by the Designer of Record. |
| 11 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 12 | 1.4 SUBMITTALS | [0] Service Entrance Available Fault Current Label[; G, [_____]] | [0] "Service Entrance Available Fault Current Label[; G, [_____]]" | Lineups are service entrance equipment. |
| 13 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 14 | 1.5.2 Manufacture Qualifications | [0] a. Switchgear must be the product of a single manufacturer. The manufacturer of the assembly must be the ma...<br>[1] b. For the equipment specified herein, the manufacturer must be ISO 9001 certified.<br>[2] c. The manufacturer or their representative must have service, repair, and technical support services avail...<br>[3] d. Switchgear must be provided by a manufacturer who offers integrated supply of switchgear enclosures, bus...<br>[4] e. The manufacturer of this equipment must have produced similar electrical equipment for a minimum period... | [0] "a. Switchgear must be the product of a single manufacturer. The man..." + [1] "b. For the equipment specified herein, the manufacturer must be ISO..." + [2] "c. The manufacturer or their representative must have service, repa..." + [4] "e. The manufacturer of this equipment must have produced similar el..." | Keep a, b, c, e. Item d (catalog/distributor wording) deleted; a covers single-source. |
| 15 | 1.5.3 Acceptance Testing Qualifications | [0] a. Testing personnel must be familiar with NETA ATS and manufacturer's testing recommendations.<br>[1] b. Testing personnel must be experienced in manufacturer's acceptance testing recommendations[ and NETA ATS...<br>[2] c. Testing must be performed by a NETA-accredited testing service. Testing service must provide a NETA-cert... | [2] "c. Testing must be performed by a NETA-accredited testing service...." | Require NETA-accredited testing service. |
| 16 | 1.5.3 Acceptance Testing Qualifications | [0] and manufacturer's acceptance testing recommendations | [0] "and manufacturer's acceptance testing recommendations" | Keep. |
| 17 | 1.5.4 Switchgear Drawings | [0] , fuses<br>[1] , current transformers, and meters | [1] ", current transformers, and meters" | No power fuses; CTs and meters shown. |
| 18 | 1.5.4 Switchgear Drawings | [0] , including fuse information (manufacturer's name, catalog number, and ratings) | (deleted) | No power fuses. |
| 19 | 1.5.4 Switchgear Drawings | [0] For Navy installations, provide electronic format curves using SKM's Power Tools for Windows device library... | (deleted) | Not a Navy project. |
| 20 | 1.5.4 Switchgear Drawings | [0] h. Relaying and SCADA equipment diagrams. | [0] "h. Relaying and SCADA equipment diagrams." | Protective relays are provided (2.2.3). |
| 21 | 1.5.4 Switchgear Drawings | [0] i. Provisions for future expansion by adding switchgear sections. | [0] "i. Provisions for future expansion by adding switchgear sections." | Data hall growth - keep. |
| 22 | 1.6.2 Assembled Operation and Maintenance Manuals | [0] e. Information on metering. | [0] "e. Information on metering." | Digital metering provided. |
| 23 | 1.6.2 Assembled Operation and Maintenance Manuals | [0] 1.6.3 Spare Parts Provide spare parts as specified below. Provide spare parts that are of the same material... | [0] "1.6.3 Spare Parts Provide spare parts as specified below. Provide s..." | Spare parts required (RFQ scope item S6). |
| 24 | 1.6.3 Spare Parts | [0] b. [_____] | [0] "b. [_____]" | Project spare parts added. |
| 25 | 1.6.3 Spare Parts | [0] _____ | text: "Quantity 1 - Electronic trip unit of each type and rating furnished; quantity 1 - circuit breaker lifting device and racking crank for each lineup; quantity 10 - indicating lamps of each type." | Project spare parts list. |
| 26 | 2.2.1 Ratings | [0] 480Y/277<br>[1] 208Y/120<br>[2] _____ | [0] "480Y/277" | Project voltage: 480Y/277 volts AC, three-phase, 4-wire. |
| 27 | 2.2.1 Ratings | [0] three-phase, [3][4]-wire<br>[1] as indicated | [0] "three-phase, [3][4]-wire" | State phases and wires. |
| 28 | 2.2.1 Ratings | [0] 3<br>[1] 4 | [1] "4" | 4-wire system. |
| 29 | 2.2.1 Ratings | [0] _____ amperes<br>[1] as indicated | text: "4000 amperes" | Project main bus rating. |
| 30 | 2.2.1 Ratings | [0] _____ rms symmetrical amperes<br>[1] as indicated | text: "65,000 rms symmetrical amperes" | Project short-circuit current rating. |
| 31 | 2.2.1 Ratings | [0] _____ | text: "65,000" | Available fault current (project value). |
| 32 | 2.2.1 Ratings | [0] as shown on the drawings | (deleted) | Value stated in the text. |
| 33 | 2.2.1 Ratings | [0] _____ | text: "65,000" | Bus withstand (project value). |
| 34 | 2.2.1 Ratings | [0] for its intended use<br>[1] as service entrance equipment | [1] "as service entrance equipment" | Service entrance equipment. |
| 35 | 2.2.2 Construction | [0] rear<br>[1] front and rear | [1] "front and rear" | Front and rear aligned lineups. |
| 36 | 2.2.2 Construction | [0] as indicated | (deleted) | Alignment stated. |
| 37 | 2.2.2 Construction | [0] with full front to rear vertical insulating barriers between adjacent sections | [0] "with full front to rear vertical insulating barriers between adjace..." | Full compartmentalization. |
| 38 | 2.2.2 Construction | [0] f. Moisture resistant coating: applied to all rough-cut edges of barriers.<br>[1] g. Switchgear: Arc-resistant[ Type 1[B][C]][ Type 2[B][C]], tested in accordance with IEEE C37.20.7. | [0] "f. Moisture resistant coating: applied to all rough-cut edges of ba..." + [1] "g. Switchgear: Arc-resistant[ Type 1[B][C]][ Type 2[B][C]], tested..." | Keep moisture coating and arc-resistant item. |
| 39 | 2.2.2 Construction | [0] Type 1[B][C]<br>[1] Type 2[B][C] | [1] "Type 2[B][C]" | Arc-resistant Type 2 (front, sides, rear). |
| 40 | 2.2.2 Construction | [0] B<br>[1] C | [0] "B" | Suffix B (LV instrument compartment door open). |
| 41 | 2.2.2.1 Enclosure | [0] outdoor | (deleted) | Indoor electrical rooms. |
| 42 | 2.2.2.1 Enclosure | [0] 3R<br>[1] 1<br>[2] _____<br>[3] as indicated<br>[4] fabricated entirely of 12 gauge ASTM A240/A240M type 304 or 304L stainless steel | [1] "1" | NEMA ICS 6 Type 1 (indoor). |
| 43 | 2.2.2.1 Enclosure | [0] hinged | [0] "hinged" | Hinged rear covers. |
| 44 | 2.2.2.1 Enclosure | [0] , and sloping roof downward toward rear | (deleted) | Indoor - no roof. |
| 45 | 2.2.2.1 Enclosure | [0] c. Front[ and rear] doors: provided with[ stainless steel] padlockable vault handles with a three point catch.<br>[1] d. Bases, frames and channels of enclosure: corrosion resistant and fabricated of[ ASTM A240/A240M type 304... | [0] "c. Front[ and rear] doors: provided with[ stainless steel] padlocka..." | Keep padlockable door handles; delete corrosion-resistant bases. |
| 46 | 2.2.2.1 Enclosure | [0] and rear | [0] "and rear" | Front and rear doors. |
| 47 | 2.2.2.1 Enclosure | [0] stainless steel | (deleted) | Indoor - standard handles. |
| 48 | 2.2.2.1 Enclosure | [0] f. Galvanized steel: ASTM A123/A123M, ASTM A653/A653M G90 coating, and ASTM A153/A153M, as applicable. Galv... | (deleted) | Indoor painted steel. |
| 49 | 2.2.2.1 Enclosure | [0] h. Paint coating system: comply with[ IEEE C57.12.28 for galvanized steel][ and][ IEEE C57.12.29 for stainl...<br>[1] i. Infrared viewing windows: install to allow the use of an infrared camera or thermal imager direct line o...<br>[2] j. Provide a continuous thermal monitoring sensors and system for cable and bus bolted connections. | [1] "i. Infrared viewing windows: install to allow the use of an infrare..." | Infrared viewing windows required; no galvanized/stainless coating system; no continuous thermal monitoring. |
| 50 | 2.2.2.2 Arc Resistance Enclosure | [0] Provide switchgear with a ventilation system that allows exhaust of arc gases regardless of the origination...<br>[1] Arc resistant switchgear must not have an arc plenum, and must require 3 meters 10 feet minimum floor-to-ce...<br>[2] Provide Arc resistant switchgear with an arc plenum included that has been tested according to IEEE C37.20.... | [2] "Provide Arc resistant switchgear with an arc plenum included that h..." | Arc plenum ducted to exterior. |
| 51 | 2.2.2.3 Bus Bars | [0] copper with silver-plated contact surfaces<br>[1] or<br>[2] aluminum with tin-plated contact surfaces | [0] "copper with silver-plated contact surfaces" | Copper bus, silver-plated contact surfaces. |
| 52 | 2.2.2.3 Bus Bars | [0] uninsulated<br>[1] insulated with an epoxy finish coating powder or insulating sleeve providing a minimum breakdown voltage of... | [0] "uninsulated" | Indoor, conditioned space. |
| 53 | 2.2.2.3 Bus Bars | [0] 100<br>[1] _____ | [0] "100" | Full-rated neutral. |
| 54 | 2.2.2.3 Bus Bars | [0] as indicated | (deleted) | Value stated. |
| 55 | 2.2.2.4 Main Section | [0] main lugs only<br>[1] an individually mounted<br>[2] drawout<br>[3] air power circuit breaker[ with current-limiting fuses]<br>[4] and a separate vertical section for the utility transformer meter compartment | text: "a drawout air power circuit breaker" | Drawout main breaker (article added for grammar). |
| 56 | 2.2.2.5 Distribution Sections | [0] s | [0] "s" | Plural. |
| 57 | 2.2.2.5 Distribution Sections | [0] [individually mounted,][drawout,]<br>[1] air power circuit breakers[ with current-limiting fuses]<br>[2] and utility transformer compartments | [0] "[individually mounted,][drawout,]" + [1] "air power circuit breakers[ with current-limiting fuses]" | Drawout power circuit breakers. |
| 58 | 2.2.2.5 Distribution Sections | [0] individually mounted,<br>[1] drawout, | text: "drawout" | Drawout (list comma removed). |
| 59 | 2.2.2.5 Distribution Sections | [0] with current-limiting fuses | (deleted) | Breakers fully rated; no current-limiting fuses. |
| 60 | 2.2.2.5 Distribution Sections | [0] 2.2.2.6 Auxiliary Sections Provide auxiliary sections consisting of indicated[ instruments,][ metering equi...<br>[1] 2.2.2.7 Handles Provide handles for individually mounted devices of the same design and method of external...<br>[2] 2.2.2.8 Seismic Equipment must be Seismic Qualified and Certified by 3rd party testing to meet ASCE 7/IBC.... | [0] "2.2.2.6 Auxiliary Sections Provide auxiliary sections consisting of..." + [1] "2.2.2.7 Handles Provide handles for individually mounted devices of..." | Keep auxiliary sections and handles; seismic design category A/B - delete seismic. |
| 61 | 2.2.2.6 Auxiliary Sections | [0] instruments,<br>[1] metering equipment,<br>[2] control equipment,<br>[3] transformer,<br>[4] and<br>[5] current transformer compartments | [0] "instruments," + [1] "metering equipment," + [2] "control equipment," + [4] "and" + [5] "current transformer compartments" | No transformer in auxiliary sections. |
| 62 | 2.2.3 Protective Device | [0] main and | [0] "main and" | Main and branch devices. |
| 63 | 2.2.3 Protective Device | [0] 120 Vac<br>[1] electrically<br>[2] manually | [0] "120 Vac" + [1] "electrically" | 120 Vac electrically operated. |
| 64 | 2.2.3 Protective Device | [0] unfused<br>[1] fused | [0] "unfused" | Unfused breakers. |
| 65 | 2.2.3 Protective Device | [0] of [_____] rms amperes symmetrical<br>[1] as indicated | [0] "of [_____] rms amperes symmetrical" | State breaker rating. |
| 66 | 2.2.3 Protective Device | [0] _____ | text: "65,000" | Breaker short-circuit rating (project value). |
| 67 | 2.2.3 Protective Device | [0] _____ | text: "480" | System voltage. |
| 68 | 2.2.3 Protective Device | [0] as indicated<br>[1] [_____] amperes | [0] "as indicated" | Frame sizes on one-line diagram. |
| 69 | 2.2.3 Protective Device | [0] c. Equip electrically operated breakers with motor-charged, stored-energy closing mechanism to permit rapid... | [0] "c. Equip electrically operated breakers with motor-charged, stored-..." | Stored-energy mechanism. |
| 70 | 2.2.3 Protective Device | [0] Modbus RTU<br>[1] Modbus TCP<br>[2] RS485<br>[3] _____ | [1] "Modbus TCP" | Relays on Ethernet (Modbus TCP). |
| 71 | 2.2.3 Protective Device | [0] (1) Overcurrent protection with time overcurrent elements for phase, neutral, and ground.<br>[1] (2) Under- and overvoltage elements for protection and control schemes.<br>[2] (3) Frequency protection with under and overfrequency elements for detection of power system frequency dist...<br>[3] e. Transformer Terminal Unit [ (1) Provide a transformer terminal unit which monitors the transformer's run...<br>[4] 2.2.4 Drawout Breakers Equip drawout breakers with disconnecting contacts, wheels, and interlocks for drawo... | [0] "(1) Overcurrent protection with time overcurrent elements for phase..." + [1] "(2) Under- and overvoltage elements for protection and control sche..." + [2] "(3) Frequency protection with under and overfrequency elements for..." + [4] "2.2.4 Drawout Breakers Equip drawout breakers with disconnecting co..." | Relay functions (1)-(3); delete transformer terminal unit; keep 2.2.4 Drawout Breakers. |
| 72 | 2.2.4 Drawout Breakers | [0] Red Indicator<br>[1] Manufacture standard indicator | [0] "Red Indicator" | Color-coded position indicators. |
| 73 | 2.2.4 Drawout Breakers | [0] Yellow Indicator<br>[1] Manufacture standard indicator | [0] "Yellow Indicator" | Color-coded position indicators. |
| 74 | 2.2.4 Drawout Breakers | [0] Blue Indicator<br>[1] Manufacture standard indicator | [0] "Blue Indicator" | Color-coded position indicators. |
| 75 | 2.2.5 Arc Mitigation | [0] a. Arc Flash Limiting Feeder breakers (1) Equip circuit breakers with Flash Limiting Feeder option for arc...<br>[1] b. Zone Selective Interlocking (1) Preserve desired selective coordination between main(s), ties(s), and fe...<br>[2] c. Energy Reduction Maintenance Setting Switch. (1) For each [Main][Tie][ or Feeder] circuit breaker, provi...<br>[3] d. Arc Flash Detection System (1) Provide an arc flash detection system to satisfy NFPA 70 Article 240.87 r...<br>[4] 2.2.6 Remote Racking Provide a remote racking mechanism to allow an operator to rack a circuit breaker in o... | [1] "b. Zone Selective Interlocking (1) Preserve desired selective coord..." + [2] "c. Energy Reduction Maintenance Setting Switch. (1) For each [Main]..." + [4] "2.2.6 Remote Racking Provide a remote racking mechanism to allow an..." | Zone selective interlocking + ERMS; keep 2.2.6 Remote Racking. No flash-limiting breakers or light-sensing relay. |
| 76 | 2.2.5 Arc Mitigation | [0] Main<br>[1] Tie<br>[2] or Feeder | text: "Main, Tie, or Feeder" | All three (list punctuation added). |
| 77 | 2.2.5 Arc Mitigation | [0] (6) Provide ERMS mode indication via remote communication network to plant control system. | [0] "(6) Provide ERMS mode indication via remote communication network t..." | ERMS status to the monitoring system. |
| 78 | 2.2.7 Electronic Trip Units | [0] main and<br>[1] distribution | [0] "main and" + [1] "distribution" | All breakers have electronic trip units. |
| 79 | 2.2.7 Electronic Trip Units | [0] as indicated | (deleted) | Applies to all breakers. |
| 80 | 2.2.7 Electronic Trip Units | [0] as indicated<br>[1] [_____] amperes<br>[2] the same as the breaker frame rating | [2] "the same as the breaker frame rating" | Sensors = frame rating. |
| 81 | 2.2.7 Electronic Trip Units | [0] as indicated<br>[1] [_____] amperes | [0] "as indicated" | Trip ratings on one-line diagram. |
| 82 | 2.2.7 Electronic Trip Units | [0] c. Ground fault protection: [ as indicated][ zero sequence sensing][ residual type sensing].<br>[1] d. Electronic trip units: provide additional features[ as indicated]: | [0] "c. Ground fault protection: [ as indicated][ zero sequence sensing]..." + [1] "d. Electronic trip units: provide additional features[ as indicated]:" | Keep ground fault and additional features. |
| 83 | 2.2.7 Electronic Trip Units | [0] as indicated<br>[1] zero sequence sensing<br>[2] residual type sensing | [2] "residual type sensing" | Residual sensing. |
| 84 | 2.2.7 Electronic Trip Units | [0] as indicated | (deleted) | Features listed below. |
| 85 | 2.2.7 Electronic Trip Units | [0] (1) [Indicated ]Breakers: include long delay pick-up and time settings, and indication of cause of circuit...<br>[1] (2) Main breakers: include[ short delay pick-up and time settings][ and][, instantaneous settings][ and][ g...<br>[2] (3) Distribution breakers: include[ short delay pick-up and time settings][, instantaneous settings][, and...<br>[3] (4) [Main ]Breakers: include a digital display for phase and ground current.<br>[4] (5) [Main ]Breakers: include a digital display for watts, vars, VA, kWh, kvarh, and kVAh.<br>[5] (6) [Main ]Breakers: include a digital display for phase voltage, and percent THD voltage and current.<br>[6] (7) [Main ]Breakers: include provisions for communication via a network twisted pair cable for remote monit...<br>[7] (8) For electronic trip units that are rated for or can be adjusted to [1,200][_____] amperes or higher, pr...<br>[8] 2.2.8 Metering [2.2.8.1 Digital Meters IEEE C37.90.1 for surge withstand. Provide true rms, plus/minus one...<br>[9] 2.2.9 Transformer Provide transformer section in switchgear in accordance with UL 1558 and as indicated. Pr...<br>[10] 2.2.10 Heaters Provide 120-volt heaters in each switchgear section. Provide heaters of sufficient capacity... | [0] "(1) [Indicated ]Breakers: include long delay pick-up and time setti..." + [1] "(2) Main breakers: include[ short delay pick-up and time settings][..." + [2] "(3) Distribution breakers: include[ short delay pick-up and time se..." + [3] "(4) [Main ]Breakers: include a digital display for phase and ground..." + [6] "(7) [Main ]Breakers: include provisions for communication via a net..." + [7] "(8) For electronic trip units that are rated for or can be adjusted..." + [8] "2.2.8 Metering [2.2.8.1 Digital Meters IEEE C37.90.1 for surge with..." + [10] "2.2.10 Heaters Provide 120-volt heaters in each switchgear section...." | Trip unit items (1)-(4), (7), (8); metering via digital meters, so (5)-(6) deleted; keep 2.2.8 Metering and 2.2.10 Heaters; delete 2.2.9 Transformer. |
| 86 | 2.2.7 Electronic Trip Units | [0] Indicated | (deleted) | Applies to all breakers. |
| 87 | 2.2.7 Electronic Trip Units | [0] short delay pick-up and time settings<br>[1] and<br>[2] , instantaneous settings<br>[3] and<br>[4] ground fault settings<br>[5] as indicated | [0] "short delay pick-up and time settings" + [2] ", instantaneous settings" + [3] "and" + [4] "ground fault settings" | Mains: LSIG. |
| 88 | 2.2.7 Electronic Trip Units | [0] short delay pick-up and time settings<br>[1] , instantaneous settings<br>[2] , and ground fault settings<br>[3] as indicated | [0] "short delay pick-up and time settings" + [1] ", instantaneous settings" + [2] ", and ground fault settings" | Feeders: LSIG (ground fault on mains and feeders). |
| 89 | 2.2.7 Electronic Trip Units | [0] Main | (deleted) | Display on all breakers. |
| 90 | 2.2.7 Electronic Trip Units | [0] Main | (deleted) | Communications on all breakers. |
| 91 | 2.2.7 Electronic Trip Units | [0] DNP3<br>[1] Modbus<br>[2] IEC 61850 | text: "Modbus" | Modbus (space added). |
| 92 | 2.2.7 Electronic Trip Units | [0] 1,200<br>[1] _____ | [0] "1,200" | NFPA 70 threshold. |
| 93 | 2.2.8 Metering | [0] 2.2.8.1 Digital Meters IEEE C37.90.1 for surge withstand. Provide true rms, plus/minus one percent accuracy...<br>[1] 2.2.8.2 Electronic Watthour Meter [ Provide as specified in Section 26 27 14.00 20 ELECTRICITY METERING 26...<br>[2] 2.2.8.3 Submetering ASHRAE 90.1 - IP. Provide submetering for [Interior lighting][, ][Exterior lighting][,... | [0] "2.2.8.1 Digital Meters IEEE C37.90.1 for surge withstand. Provide t..." | Digital meters (digital multi-function meter on each main); no utility-style watthour meter or submetering. |
| 94 | 2.2.8.1 Digital Meters | [0] (1) Multi-Function Meter: Display a selected phase to neutral voltage, phase to phase voltage, percent phas...<br>[1] (2) Power Meter: Display Watts, VARs, and selected KVA/PF. Detected alarm conditions include over/under KVA...<br>[2] (3) Volt Meter: Provide capability to be selectable between display of the three phases of phase to neutral...<br>[3] (4) Ammeter: Display phase A, B, and C currents. Detected alarm conditions include over/under current, over...<br>[4] (5) Digital Watthour Meter: Provide a single selectable display for watts, total kilowatt hours (kWh) and w... | [0] "(1) Multi-Function Meter: Display a selected phase to neutral volta..." | Multi-function meter. |
| 95 | 2.2.8.1 Digital Meters | [0] input from standard 5A secondary instrument transformers<br>[1] and<br>[2] direct voltage monitoring range to [300][600] volts, phase to phase | [0] "input from standard 5A secondary instrument transformers" + [1] "and" + [2] "direct voltage monitoring range to [300][600] volts, phase to phase" | CT input and direct voltage input. |
| 96 | 2.2.8.1 Digital Meters | [0] 300<br>[1] 600 | [1] "600" | 480 V system. |
| 97 | 2.2.8.1 Digital Meters | [0] RTU | [0] "RTU" | Modbus RTU. |
| 98 | 2.2.8.1 Digital Meters | [0] RS232C<br>[1] RS485 | [1] "RS485" | RS485. |
| 99 | 2.2.8.1 Digital Meters | [0] and an independently addressable [RS232C][RS485] serial port | (deleted) | Single port. |
| 100 | 2.2.8.1 Digital Meters | [0] h. Provide meter with a display of Total Harmonic Distortion (THD) measurement to a minimum of the thirty-f...<br>[1] i. Include historical trend logging capability with the ability to store up to 100,000 data points with int...<br>[2] j. Provide event waveform recording triggered by the rms of 2 cycles of voltage or current exceeding progra... | [0] "h. Provide meter with a display of Total Harmonic Distortion (THD)..." + [1] "i. Include historical trend logging capability with the ability to..." + [2] "j. Provide event waveform recording triggered by the rms of 2 cycle..." | THD, trend logging and waveform capture. |
| 101 | 2.2.10 Heaters | [0] and humidistat | [0] "and humidistat" | Thermostat and humidistat. |
| 102 | 2.2.10 Heaters | [0] Provide humidistat with a range of 30 to 60 percent relative humidity. | [0] "Provide humidistat with a range of 30 to 60 percent relative humidity." | Keep. |
| 103 | 2.2.10 Heaters | [0] Energize electric heaters in switchgear assemblies while the equipment is in storage or in place prior to b... | [0] "Energize electric heaters in switchgear assemblies while the equipm..." | Long storage before energization - keep. |
| 104 | 2.2.12 Standard Indicating Light | [0] showing on, off, stand-by, automatic, manual depending on the application<br>[1] as indicated on the plans | [1] "as indicated on the plans" | As indicated on plans. |
| 105 | 2.2.12 Standard Indicating Light | [0] metal bezel | [0] "metal bezel" | Metal bezel. |
| 106 | 2.2.12 Standard Indicating Light | [0] 120 VAC<br>[1] 24 VDC<br>[2] 125VDC | [0] "120 VAC" | 120 VAC control. |
| 107 | 2.2.13 Wire Marking | [0] Provide factory installed, white, plastic tubing, heat stamped with black block type letters.<br>[1] Each control wire must be marked to the origin zone/wire name/destination zone over the entire length of th... | [1] "Each control wire must be marked to the origin zone/wire name/desti..." | Cured-ink wire marking (reads with 'on factory-installed wiring'). |
| 108 | 2.2.13 Wire Marking | [0] For all shipping split control wires, provide plug-in terminal blocks. Terminal connections to remote devic... | [0] "For all shipping split control wires, provide plug-in terminal bloc..." | Keep. |
| 109 | 2.4 FIELD FABRICATED NAMEPLATES | [0] black<br>[1] _____ | [0] "black" | Black core. |
| 110 | 2.4 FIELD FABRICATED NAMEPLATES | [0] Provide red laminated plastic label with white center core where indicated. | (deleted) | No emergency breakers in these lineups. |
| 111 | 2.5.2 Switchgear Design Tests | [0] IEEE C37.20.1 and UL 1558<br>[1] IEEE C37.20.1, IEEE C37.20.7, and UL 1558 | [1] "IEEE C37.20.1, IEEE C37.20.7, and UL 1558" | Arc-resistant design tests. |
| 112 | 2.5.2.1 Design Tests | [0] 2.5.2.2 Additional Design Tests In addition to normal design tests, perform the following tests on the actu... | (deleted) | Main bus not greater than 4000 A. |
| 113 | 2.5.3 Switchgear Production Tests | [0] 2.5.4 Cybersecurity Equipment Furnish cybersecurity documentation as outlined in Section 25 05 11 CYBERSECU...<br>[1] 2.6 COORDINATED POWER SYSTEM PROTECTION Provide a power system study as specified in Section 26 05 73 POWER... | (deleted) | Delete cybersecurity paragraph and power system study (study by the Engineer). |
| 114 | 2.7 ARC FLASH WARNING LABEL | [0] Provide warning label data from Section 26 05 73 POWER SYSTEM STUDIES. | [0] "Provide warning label data from Section 26 05 73 POWER SYSTEM STUDIES." | Label data from the Engineer's study. |
| 115 | 2.7 ARC FLASH WARNING LABEL | [0] 2.8 SERVICE ENTRANCE AVAILABLE FAULT CURRENT LABEL Provide label on exterior of switchgear used as service...<br>[1] 2.9 MIMIC BUS LABELING Provide a mimic bus on the front of the equipment to diagrammatically show the inter... | [0] "2.8 SERVICE ENTRANCE AVAILABLE FAULT CURRENT LABEL Provide label on..." + [1] "2.9 MIMIC BUS LABELING Provide a mimic bus on the front of the equi..." | Service entrance label and mimic bus. |
| 116 | 3.1 INSTALLATION | [0] IEEE C2<br>[1] NFPA 70 | [1] "NFPA 70" | NFPA 70. |
| 117 | 3.1 INSTALLATION | [0] 3.2 GROUNDING [NFPA 70][IEEE C2], except maximum resistance-to-ground of grounding electrode system must be... | [0] "3.2 GROUNDING [NFPA 70][IEEE C2], except maximum resistance-to-grou..." | Keep grounding paragraph. |
| 118 | 3.2 GROUNDING | [0] NFPA 70<br>[1] IEEE C2 | [0] "NFPA 70" | NFPA 70. |
| 119 | 3.2 GROUNDING | [0] 5<br>[1] 25 | [0] "5" | 5 ohms (data center). |
| 120 | 3.2 GROUNDING | [0] 5<br>[1] 25 | [0] "5" | 5 ohms (data center). |
| 121 | 3.5 FIELD QUALITY CONTROL | [0] Submit request for settings of breakers to the Contracting Officer after approval of switchgear and at leas...<br>[1] Submit Required Settings of breakers to the Contracting Officer after approval of switchgear and at least 3... | [1] "Submit Required Settings of breakers to the Contracting Officer aft..." | Required Settings (see 1.4). |
| 122 | 3.5.1.1 Switchgear | [0] per NETA ATS 7.1 A and values per 7.1 C. | [0] "per NETA ATS 7.1 A and values per 7.1 C." | Keep NETA ATS paragraph references. |
| 123 | 3.5.1.1 Switchgear | [0] (1) Compare equipment nameplate data with specifications and approved shop drawings. (2) Inspect physical,... | [0] "(1) Compare equipment nameplate data with specifications and approv..." | Keep inspection list. |
| 124 | 3.5.1.1 Switchgear | [0] fuse and | (deleted) | No power fuses. |
| 125 | 3.5.1.1 Switchgear | [0] and operation | [0] "and operation" | Keep. |
| 126 | 3.5.1.1 Switchgear | [0] per NETA ATS 7.1 B and values per 7.1 D. | [0] "per NETA ATS 7.1 B and values per 7.1 D." | Keep NETA ATS paragraph references. |
| 127 | 3.5.1.1 Switchgear | [0] (6) Perform phasing check on double-ended switchgear to ensure correct bus phasing from each source.<br>[1] (7) Verify operation of switchgear heaters. | [0] "(6) Perform phasing check on double-ended switchgear to ensure corr..." + [1] "(7) Verify operation of switchgear heaters." | Main-tie-main lineups; heaters provided. |
| 128 | 3.5.1.2 Circuit Breakers - Low Voltage - Power | [0] per NETA ATS 7.6.1.2 A and values 7.6.1.2 C. | [0] "per NETA ATS 7.6.1.2 A and values 7.6.1.2 C." | Keep NETA ATS paragraph references. |
| 129 | 3.5.1.2 Circuit Breakers - Low Voltage - Power | [0] per NETA ATS 7.6.1.2 B and values 7.6.1.2 D. | [0] "per NETA ATS 7.6.1.2 B and values 7.6.1.2 D." | Keep NETA ATS paragraph references. |
| 130 | 3.5.1.2 Circuit Breakers - Low Voltage - Power | [0] (6) Determine short-time pickup and delay by primary current injection.<br>[1] (7) Determine ground-fault pickup and delay by primary current injection.<br>[2] (8) Determine instantaneous pickup value by primary current injection.<br>[3] (9) Activate auxiliary protective devices, such as ground-fault or undervoltage relays, to ensure operation... | [0] "(6) Determine short-time pickup and delay by primary current inject..." + [1] "(7) Determine ground-fault pickup and delay by primary current inje..." + [2] "(8) Determine instantaneous pickup value by primary current injection." + [3] "(9) Activate auxiliary protective devices, such as ground-fault or..." | LSIG trip units, electrically operated. |
| 131 | 3.5.1.3 Current Transformers | [0] per NETA ATS 7.10.1 A and values 7.10.1 C. | [0] "per NETA ATS 7.10.1 A and values 7.10.1 C." | Keep NETA ATS paragraph references. |
| 132 | 3.5.1.3 Current Transformers | [0] (1) Compare equipment nameplate data with specifications and approved shop drawings. (2) Inspect physical a... | [0] "(1) Compare equipment nameplate data with specifications and approv..." | Keep inspection list. |
| 133 | 3.5.1.3 Current Transformers | [0] per NETA ATS 7.10.1 B and values 7.10.1 D. | [0] "per NETA ATS 7.10.1 B and values 7.10.1 D." | Keep NETA ATS paragraph references. |
| 134 | 3.5.1.3 Current Transformers | [0] (1) Perform resistance measurements through all bolted connections with low-resistance ohmmeter, if applica... | [0] "(1) Perform resistance measurements through all bolted connections..." | Keep. |
| 135 | 3.5.1.4 Metering and Instrumentation | [0] per NETA ATS 7.11.2 A and values 7.11.2 C. | [0] "per NETA ATS 7.11.2 A and values 7.11.2 C." | Keep NETA ATS paragraph references. |
| 136 | 3.5.1.4 Metering and Instrumentation | [0] per NETA ATS 7.11.2 B and values 7.11.2 D. | [0] "per NETA ATS 7.11.2 B and values 7.11.2 D." | Keep NETA ATS paragraph references. |
| 137 | 3.5.1.4 Metering and Instrumentation | [0] (1) Determine accuracy of meters at 25, 50, 75, and 100 percent of full scale. (2) Calibrate watthour meter... | [0] "(1) Determine accuracy of meters at 25, 50, 75, and 100 percent of..." | Keep. |
| 138 | 3.5.1.5 Grounding System | [0] per NETA ATS 7.13 A and values 7.13 C. | [0] "per NETA ATS 7.13 A and values 7.13 C." | Keep NETA ATS paragraph references. |
| 139 | 3.5.1.5 Grounding System | [0] (1) Inspect ground system for compliance with contract plans and specifications. | [0] "(1) Inspect ground system for compliance with contract plans and sp..." | Keep. |
| 140 | 3.5.1.5 Grounding System | [0] per NETA ATS 7.13 B and values 7.13 D. | [0] "per NETA ATS 7.13 B and values 7.13 D." | Keep NETA ATS paragraph references. |
| 141 | 3.5.1.5 Grounding System | [0] (1) IEEE 81. Perform ground-impedance measurements utilizing the fall-of-potential method. On systems consi...<br>[1] 3.5.1.6 Cybersecurity Installation Provide product information for all components in switchgear that need c... | [0] "(1) IEEE 81. Perform ground-impedance measurements utilizing the fa..." | Keep ground tests; delete cybersecurity installation paragraph. |

## Paragraph renumbering after deletions

| UFGS | Project edition | Title |
|---|---|---|
| 2.2.10 | 2.2.9 | Heaters |
| 2.2.11 | 2.2.10 | Terminal Boards |
| 2.2.12 | 2.2.11 | Standard Indicating Light |
| 2.2.13 | 2.2.12 | Wire Marking |
| 2.7 | 2.6 | ARC FLASH WARNING LABEL |
| 2.8 | 2.7 | SERVICE ENTRANCE AVAILABLE FAULT CURRENT LABEL |
| 2.9 | 2.8 | MIMIC BUS LABELING |

## References removed (not cited in the project edition)

- ASCE 7
- ASHRAE 90.1 - IP
- ASTM A123/A123M
- ASTM A153/A153M
- ASTM A240/A240M
- ASTM A653/A653M
- ASTM D149
- IEEE 1584
- IEEE C2
- IEEE C57.12.28
- IEEE C57.12.29
- IEEE C57.13
