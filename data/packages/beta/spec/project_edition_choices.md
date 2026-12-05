# Project edition choices - Section 26 24 13 SWITCHBOARDS (Project Beta - Edge Data Center)

Source: UFGS 26 24 13 guide specification (public domain, Whole Building Design Guide), `data/specs/ufgs/UFGS_26_24_13.pdf`.
Output: `data/packages/beta/spec/Section_26_24_13_Project_Beta.pdf`. Regenerate with `uv run python scripts/make_project_specs.py`.

How the edition was produced: editor NOTE blocks, the UFGS banner and page footers were removed; every bracket group was resolved by the rules in `scripts/make_project_specs.py` (top-down: options inside a deleted group are never evaluated); blanks were filled with the project values below or the option "as indicated"; paragraphs were renumbered and list items re-lettered after deletions; the reference list was reduced to the publications cited in the edited text. All other wording is the UFGS wording.

## Project values (from data/packages/manifest.yaml)

| Item | Value |
|---|---|
| voltage | 480Y/277 volts AC, three-phase, 4-wire |
| main_bus | 3000 amperes (SWBD-1), 2000 amperes (SWBD-2) |
| short_circuit_rating | 50,000 rms symmetrical amperes (SWBD-1), 42,000 (SWBD-2) |
| bus_material | copper |
| enclosure | NEMA 1 |
| ul | UL 891 |
| main_device | insulated case circuit breaker, drawout |
| warranty | 3 years |

## Project additions (not in the UFGS text)

- **1.3**: For this project, "Government" and "Contracting Officer" mean the Owner, Beta Edge Infra Pvt Ltd, acting through the Owner's Representative, and "Engineer" and "Designer of Record" mean the Owner's electrical engineer of record.
- **1.7**: Provide a written manufacturer's warranty for the switchboards, including all components and accessories furnished under this section, covering parts, labor, and travel for a period of 3 years from the date of substantial completion.

## Edits outside the bracket choices

- SD-07 cybersecurity certificate deleted (paragraph 3.5.1.7 not used).
- UFGS 3.5.1.3 heading and its bracketed subtitle joined into one title line.

## Bracket decisions (104)

Location is the governing UFGS paragraph (original numbering). Options are shown as written in the guide (nested brackets kept); `[n]` is the option index.

| # | Location (UFGS) | Original options | Chosen | Reason |
|---|---|---|---|---|
| 1 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 2 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 3 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 4 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 5 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 6 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 7 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 8 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 9 | 1.4 SUBMITTALS | [0] Request for Settings[; G, [_____]]<br>[1] Required Settings[; G, [_____]] | [1] "Required Settings[; G, [_____]]" | Protective device settings furnished by the Designer of Record. |
| 10 | 1.4 SUBMITTALS | [0] ; G, [_____] | text: "; G" | Keep 'G' (approval required; Government = Owner per 1.3). Army approving-authority code not used. |
| 11 | 1.4 SUBMITTALS | [0] Service Entrance Available Fault Current Label[; G, [_____]] | (deleted) | Switchboards are fed from owner transformers; not service equipment. |
| 12 | 1.5.2 Switchboard Drawings | [0] , fuses<br>[1] , current transformers, and meters | [1] ", current transformers, and meters" | No power fuses; CTs and meters shown. |
| 13 | 1.5.2 Switchboard Drawings | [0] , including fuse information (manufacturer's name, catalog number, and ratings) | (deleted) | No power fuses. |
| 14 | 1.5.2 Switchboard Drawings | [0] For Navy installations, provide electronic format curves using SKM's Power Tools for Windows device library... | (deleted) | Not a Navy project. |
| 15 | 1.5.2 Switchboard Drawings | [0] h. Provisions for future expansion by adding switchboard sections. | (deleted) | No future sections planned. |
| 16 | 1.6.2 Assembled Operation and Maintenance Manuals | [0] e. Information on metering. | [0] "e. Information on metering." | Digital metering provided. |
| 17 | 1.6.2 Assembled Operation and Maintenance Manuals | [0] 1.6.3 Spare Parts Provide spare parts as specified below. Provide spare parts that are of the same material... | [0] "1.6.3 Spare Parts Provide spare parts as specified below. Provide s..." | Spare parts required. |
| 18 | 1.6.3 Spare Parts | [0] b. [_____] | [0] "b. [_____]" | Project spare parts added. |
| 19 | 1.6.3 Spare Parts | [0] _____ | text: "Quantity 1 - Molded-case circuit breaker of each frame size and trip rating used for feeders rated 250 amperes and below; quantity 6 - indicating lamps of each type; quantity 1 - touch-up paint kit." | Project spare parts list. |
| 20 | 2.2.1 Ratings | [0] 480Y/277<br>[1] 208Y/120<br>[2] _____ | [0] "480Y/277" | Project voltage: 480Y/277 volts AC, three-phase, 4-wire. |
| 21 | 2.2.1 Ratings | [0] three-phase, [3][4]-wire<br>[1] as indicated | [0] "three-phase, [3][4]-wire" | State phases and wires. |
| 22 | 2.2.1 Ratings | [0] 3<br>[1] 4 | [1] "4" | 4-wire system. |
| 23 | 2.2.1 Ratings | [0] _____ amperes<br>[1] as indicated | text: "3000 amperes (SWBD-1); 2000 amperes (SWBD-2)" | Project main bus ratings per switchboard. |
| 24 | 2.2.1 Ratings | [0] _____ rms symmetrical amperes<br>[1] as indicated | text: "50,000 rms symmetrical amperes (SWBD-1); 42,000 rms symmetrical amperes (SWBD-2)" | Project short-circuit ratings per switchboard. |
| 25 | 2.2.1 Ratings | [0] as service entrance equipment | (deleted) | Not service equipment. |
| 26 | 2.2.2 Construction | [0] bolted together to form a rigid assembly | [0] "bolted together to form a rigid assembly" | Keep. |
| 27 | 2.2.2 Construction | [0] rear<br>[1] front and rear | [1] "front and rear" | Front and rear aligned. |
| 28 | 2.2.2 Construction | [0] as indicated | (deleted) | Alignment stated. |
| 29 | 2.2.2 Construction | [0] c. Rear aligned switchboards: front accessible load connections.<br>[1] d. Front and rear aligned switchboards[: rear accessible load connections]. | [1] "d. Front and rear aligned switchboards[: rear accessible load conne..." | Front and rear aligned with rear load connections. |
| 30 | 2.2.2 Construction | [0] : rear accessible load connections | [0] ": rear accessible load connections" | Keep. |
| 31 | 2.2.2.1 Enclosure | [0] 3R<br>[1] 1<br>[2] _____<br>[3] as indicated<br>[4] fabricated entirely of 12 gauge ASTM A240/A240M type 304 or 304L stainless steel | [1] "1" | NEMA ICS 6 Type 1 (indoor). |
| 32 | 2.2.2.1 Enclosure | [0] hinged | [0] "hinged" | Hinged rear covers. |
| 33 | 2.2.2.1 Enclosure | [0] , and sloping roof downward toward rear | (deleted) | Indoor - no roof. |
| 34 | 2.2.2.1 Enclosure | [0] c. Front[ and rear] doors: provided with[ stainless steel] padlockable vault handles with a three point catch.<br>[1] d. Bases, frames and channels of enclosure: corrosion resistant and fabricated of[ ASTM A240/A240M type 304... | [0] "c. Front[ and rear] doors: provided with[ stainless steel] padlocka..." | Keep padlockable handles; delete corrosion-resistant bases. |
| 35 | 2.2.2.1 Enclosure | [0] and rear | (deleted) | Front doors only. |
| 36 | 2.2.2.1 Enclosure | [0] stainless steel | (deleted) | Indoor - standard handles. |
| 37 | 2.2.2.1 Enclosure | [0] f. Galvanized steel: ASTM A123/A123M, ASTM A653/A653M G90 coating, and ASTM A153/A153M, as applicable. Galv... | (deleted) | Indoor painted steel. |
| 38 | 2.2.2.1 Enclosure | [0] h. Paint coating system: comply with[ IEEE C57.12.28 for galvanized steel][ and][ IEEE C57.12.29 for stainl... | (deleted) | Indoor painted steel. |
| 39 | 2.2.2.2 Bus Bars | [0] copper with silver-plated contact surfaces<br>[1] or<br>[2] aluminum with tin-plated contact surfaces | [0] "copper with silver-plated contact surfaces" | Copper bus (project requirement). |
| 40 | 2.2.2.2 Bus Bars | [0] uninsulated<br>[1] insulated with a tape wrap or insulating sleeve providing a minimum breakdown voltage of 16,000 volts per A... | [0] "uninsulated" | Conditioned electrical room. |
| 41 | 2.2.2.2 Bus Bars | [0] 100<br>[1] _____ | [0] "100" | Full-rated neutral. |
| 42 | 2.2.2.2 Bus Bars | [0] as indicated | (deleted) | Value stated. |
| 43 | 2.2.2.3 Main Section | [0] a combination section with[ molded-case circuit breakers] for the[ main and] branch devices as indicated<br>[1] main lugs only<br>[2] an individually mounted [fixed][ drawout][ air power circuit breaker[ with current-limiting fuses]][ insula...<br>[3] and utility transformer compartment | [2] "an individually mounted [fixed][ drawout][ air power circuit breake..." | Main device: insulated case circuit breaker, drawout. |
| 44 | 2.2.2.3 Main Section | [0] fixed<br>[1] drawout<br>[2] air power circuit breaker[ with current-limiting fuses]<br>[3] insulated-case circuit breaker<br>[4] molded-case circuit breaker | [1] "drawout" + [3] "insulated-case circuit breaker" | Drawout insulated-case main breaker. |
| 45 | 2.2.2.3 Main Section | [0] 2.2.2.4 Distribution Sections Provide the distribution section[s] consisting of[ [individually mounted,][dr...<br>[1] 2.2.2.5 Auxiliary Sections Provide auxiliary sections consisting of indicated[ instruments,][ metering equi...<br>[2] 2.2.2.6 Handles Provide handles for individually mounted devices of the same design and method of external... | [0] "2.2.2.4 Distribution Sections Provide the distribution section[s] c..." + [1] "2.2.2.5 Auxiliary Sections Provide auxiliary sections consisting of..." + [2] "2.2.2.6 Handles Provide handles for individually mounted devices of..." | Keep distribution, auxiliary sections and handles. |
| 46 | 2.2.2.4 Distribution Sections | [0] s | [0] "s" | Plural. |
| 47 | 2.2.2.4 Distribution Sections | [0] [individually mounted,][drawout,]<br>[1] air power circuit breakers[ with current-limiting fuses]<br>[2] insulated-case circuit breakers<br>[3] molded-case circuit breakers<br>[4] and utility transformer compartments | [3] "molded-case circuit breakers" | Group-mounted molded-case feeders. |
| 48 | 2.2.2.5 Auxiliary Sections | [0] instruments,<br>[1] metering equipment,<br>[2] control equipment,<br>[3] transformer,<br>[4] and<br>[5] current transformer compartments | [0] "instruments," + [1] "metering equipment," + [2] "control equipment," + [4] "and" + [5] "current transformer compartments" | No transformer in auxiliary sections. |
| 49 | 2.2.3 Protective Device | [0] main and | [0] "main and" | Main and branch devices. |
| 50 | 2.2.3 Protective Device | [0] 2.2.3.1 Power Circuit Breaker Provide the following: a. IEEE C37.13. [120 Vac][ electrically][ manually] op...<br>[1] 2.2.3.2 Insulated-Case Breaker Provide the following: a. UL 489. UL listed and labeled,[ 100 percent rated...<br>[2] 2.2.3.3 Molded-Case Circuit Breaker Provide the following: a. UL 489. UL listed and labeled,[ 100 percent r...<br>[3] 2.2.3.4 Fusible Switches Provide the following: a. Fusible Switches: quick-make, quick-break, hinged-door t...<br>[4] 2.2.3.5 Integral Combination Breaker and Current-Limiting Fuses Provide the following: a. UL 489. b. Integr...<br>[5] 2.2.4 Drawout Breakers Provide drawout breakers[ as indicated][_____]. Equip drawout breakers with disconne... | [1] "2.2.3.2 Insulated-Case Breaker Provide the following: a. UL 489. UL..." + [2] "2.2.3.3 Molded-Case Circuit Breaker Provide the following: a. UL 48..." + [5] "2.2.4 Drawout Breakers Provide drawout breakers[ as indicated][____..." | Insulated-case main and molded-case feeders; keep 2.2.4 Drawout Breakers. No power breakers, fusible switches or integral fuse breakers. |
| 51 | 2.2.3.2 Insulated-Case Breaker | [0] 100 percent rated main breaker<br>[1] standard rated branch breakers | [0] "100 percent rated main breaker" | 100 percent rated main. |
| 52 | 2.2.3.2 Insulated-Case Breaker | [0] electrically | [0] "electrically" | Electrically operated main. |
| 53 | 2.2.3.2 Insulated-Case Breaker | [0] manually | (deleted) | Electrically operated main. |
| 54 | 2.2.3.2 Insulated-Case Breaker | [0] of [_____] rms symmetrical amperes<br>[1] as indicated | [0] "of [_____] rms symmetrical amperes" | State breaker rating. |
| 55 | 2.2.3.2 Insulated-Case Breaker | [0] _____ | text: "50,000 (SWBD-1) and 42,000 (SWBD-2)" | Breaker rating = switchboard rating. |
| 56 | 2.2.3.2 Insulated-Case Breaker | [0] _____ | text: "480" | System voltage. |
| 57 | 2.2.3.2 Insulated-Case Breaker | [0] [_____] amperes<br>[1] as indicated | [1] "as indicated" | Frame sizes on one-line diagram. |
| 58 | 2.2.3.3 Molded-Case Circuit Breaker | [0] 100 percent rated main breaker<br>[1] standard rated branch breakers | [1] "standard rated branch breakers" | Standard rated feeders. |
| 59 | 2.2.3.3 Molded-Case Circuit Breaker | [0] electrically<br>[1] manually | [1] "manually" | Manually operated feeders. |
| 60 | 2.2.3.3 Molded-Case Circuit Breaker | [0] [_____] rms symmetrical amperes<br>[1] as indicated | [0] "[_____] rms symmetrical amperes" | State breaker rating. |
| 61 | 2.2.3.3 Molded-Case Circuit Breaker | [0] _____ | text: "50,000 (SWBD-1) and 42,000 (SWBD-2)" | Breaker rating = switchboard rating. |
| 62 | 2.2.3.3 Molded-Case Circuit Breaker | [0] _____ | text: "480" | System voltage. |
| 63 | 2.2.3.3 Molded-Case Circuit Breaker | [0] [_____] amperes<br>[1] as indicated | [1] "as indicated" | Frame sizes on one-line diagram. |
| 64 | 2.2.4 Drawout Breakers | [0] as indicated<br>[1] _____ | text: "for the main circuit breaker of each switchboard" | Main breakers drawout. |
| 65 | 2.2.5 Electronic Trip Units | [0] main and<br>[1] distribution | [0] "main and" + [1] "distribution" | Mains and large feeders. |
| 66 | 2.2.5 Electronic Trip Units | [0] as indicated | [0] "as indicated" | Electronic trip on breakers indicated (small feeders thermal-magnetic). |
| 67 | 2.2.5 Electronic Trip Units | [0] as indicated<br>[1] [_____] amperes<br>[2] the same as the breaker frame rating | [2] "the same as the breaker frame rating" | Sensors = frame rating. |
| 68 | 2.2.5 Electronic Trip Units | [0] as indicated<br>[1] [_____] amperes | [0] "as indicated" | Trip ratings on one-line diagram. |
| 69 | 2.2.5 Electronic Trip Units | [0] c. Ground fault protection: [ as indicated][ zero sequence sensing][ residual type sensing].<br>[1] d. Electronic trip units: provide additional features[ as indicated]: | [0] "c. Ground fault protection: [ as indicated][ zero sequence sensing]..." + [1] "d. Electronic trip units: provide additional features[ as indicated]:" | Keep ground fault and additional features. |
| 70 | 2.2.5 Electronic Trip Units | [0] as indicated<br>[1] zero sequence sensing<br>[2] residual type sensing | [2] "residual type sensing" | Residual sensing. |
| 71 | 2.2.5 Electronic Trip Units | [0] as indicated | (deleted) | Features listed below. |
| 72 | 2.2.5 Electronic Trip Units | [0] (1) [Indicated ]Breakers: include long delay pick-up and time settings, and LED indication of cause of circ...<br>[1] (2) Main breakers: include[ short delay pick-up and time settings][ and][, instantaneous settings][ and][ g...<br>[2] (3) Distribution breakers: include[ short delay pick-up and time settings][, instantaneous settings][, and...<br>[3] (4) [Main ]Breakers: include a digital display for phase and ground current.<br>[4] (5) [Main ]Breakers: include a digital display for watts, vars, VA, kWh, kvarh, and kVAh.<br>[5] (6) [Main ]Breakers: include a digital display for phase voltage, and percent THD voltage and current.<br>[6] (7) [Main ]Breakers: include provisions for communication via a network twisted pair cable for remote monit...<br>[7] (8) For electronic trip units that are rated for or can be adjusted to 1,200 amperes or higher, provide arc...<br>[8] 2.2.6 Metering [2.2.6.1 Digital Meters IEEE C37.90.1 for surge withstand. Provide true rms, plus/minus one...<br>[9] 2.2.7 Transformer Provide transformer section in switchboard in accordance with UL 891 and as indicated. Pr...<br>[10] 2.2.8 Heaters Provide 120-volt heaters in each switchboard section. Provide heaters of sufficient capacity... | [0] "(1) [Indicated ]Breakers: include long delay pick-up and time setti..." + [1] "(2) Main breakers: include[ short delay pick-up and time settings][..." + [2] "(3) Distribution breakers: include[ short delay pick-up and time se..." + [3] "(4) [Main ]Breakers: include a digital display for phase and ground..." + [6] "(7) [Main ]Breakers: include provisions for communication via a net..." + [7] "(8) For electronic trip units that are rated for or can be adjusted..." + [8] "2.2.6 Metering [2.2.6.1 Digital Meters IEEE C37.90.1 for surge with..." + [10] "2.2.8 Heaters Provide 120-volt heaters in each switchboard section...." | Trip unit items (1)-(4), (7), (8); keep 2.2.6 Metering and 2.2.8 Heaters; delete 2.2.7 Transformer. |
| 73 | 2.2.5 Electronic Trip Units | [0] Indicated | (deleted) | Applies to breakers with electronic trip units. |
| 74 | 2.2.5 Electronic Trip Units | [0] short delay pick-up and time settings<br>[1] and<br>[2] , instantaneous settings<br>[3] and<br>[4] ground fault settings<br>[5] as indicated | [0] "short delay pick-up and time settings" + [2] ", instantaneous settings" + [3] "and" + [4] "ground fault settings" | Mains: LSIG. |
| 75 | 2.2.5 Electronic Trip Units | [0] short delay pick-up and time settings<br>[1] , instantaneous settings<br>[2] , and ground fault settings<br>[3] as indicated | [0] "short delay pick-up and time settings" + [1] ", instantaneous settings" + [2] ", and ground fault settings" | Feeders with electronic trips: LSIG. |
| 76 | 2.2.5 Electronic Trip Units | [0] Main | [0] "Main" | Main breakers only. |
| 77 | 2.2.5 Electronic Trip Units | [0] Main | [0] "Main" | Main breakers only. |
| 78 | 2.2.5 Electronic Trip Units | [0] DNP3<br>[1] Modbus<br>[2] IEC 61850 | text: "Modbus" | Modbus (space added). |
| 79 | 2.2.6 Metering | [0] 2.2.6.1 Digital Meters IEEE C37.90.1 for surge withstand. Provide true rms, plus/minus one percent accuracy...<br>[1] 2.2.6.2 Electronic Watthour Meter [ Provide as specified in Section [26 27 14.00 20 ELECTRICITY METERING][...<br>[2] 2.2.6.3 Submetering ASHRAE 90.1 - IP. Provide submetering for [_____]. | [0] "2.2.6.1 Digital Meters IEEE C37.90.1 for surge withstand. Provide t..." | Digital meters; no utility-style watthour meter or submetering. |
| 80 | 2.2.6.1 Digital Meters | [0] (1) Multi-Function Meter: Display a selected phase to neutral voltage, phase to phase voltage, percent phas...<br>[1] (2) Power Meter: Display Watts, VARs, and selected KVA/PF. Detected alarm conditions include over/under KVA...<br>[2] (3) Volt Meter: Provide capability to be selectable between display of the three phases of phase to neutral...<br>[3] (4) Ammeter: Display phase A, B, and C currents. Detected alarm conditions include over/under current, over...<br>[4] (5) Digital Watthour Meter: Provide a single selectable display for watts, total kilowatt hours (kWh) and w... | [0] "(1) Multi-Function Meter: Display a selected phase to neutral volta..." | Multi-function meter. |
| 81 | 2.2.6.1 Digital Meters | [0] input from standard 5A secondary instrument transformers<br>[1] and<br>[2] direct voltage monitoring range to [300][600] volts, phase to phase | [0] "input from standard 5A secondary instrument transformers" + [1] "and" + [2] "direct voltage monitoring range to [300][600] volts, phase to phase" | CT input and direct voltage input. |
| 82 | 2.2.6.1 Digital Meters | [0] 300<br>[1] 600 | [1] "600" | 480 V system. |
| 83 | 2.2.6.1 Digital Meters | [0] RTU | [0] "RTU" | Modbus RTU. |
| 84 | 2.2.6.1 Digital Meters | [0] RS232C<br>[1] RS485 | [1] "RS485" | RS485. |
| 85 | 2.2.6.1 Digital Meters | [0] and an independently addressable [RS232C][RS485] serial port | (deleted) | Single port. |
| 86 | 2.2.6.1 Digital Meters | [0] h. Provide meter with a display of Total Harmonic Distortion (THD) measurement to a minimum of the thirty-f...<br>[1] i. Include historical trend logging capability with the ability to store up to 100,000 data points with int...<br>[2] j. Provide event waveform recording triggered by the rms of 2 cycles of voltage or current exceeding progra... | [0] "h. Provide meter with a display of Total Harmonic Distortion (THD)..." | THD display only. |
| 87 | 2.2.8 Heaters | [0] and humidistat | [0] "and humidistat" | Humid monsoon climate - thermostat and humidistat. |
| 88 | 2.2.8 Heaters | [0] Provide humidistat with a range of 30 to 60 percent relative humidity. | [0] "Provide humidistat with a range of 30 to 60 percent relative humidity." | Keep. |
| 89 | 2.2.8 Heaters | [0] Energize electric heaters in switchboard assemblies while the equipment is in storage or in place prior to... | [0] "Energize electric heaters in switchboard assemblies while the equip..." | Keep. |
| 90 | 2.4 FIELD FABRICATED NAMEPLATES | [0] black<br>[1] _____ | [0] "black" | Black core. |
| 91 | 2.4 FIELD FABRICATED NAMEPLATES | [0] Provide red laminated plastic label with white center core where indicated. | (deleted) | No emergency breakers. |
| 92 | 2.5.2.1 Design Tests | [0] 2.5.2.2 Additional Design Tests In addition to normal design tests, perform the following tests on the actu... | (deleted) | Main bus not greater than 4000 A. |
| 93 | 2.5.3 Switchboard Production Tests | [0] 2.6 COORDINATED POWER SYSTEM PROTECTION Provide a power system study as specified in Section 26 05 73 POWER... | (deleted) | Study by the Engineer. |
| 94 | 2.7 ARC FLASH WARNING LABEL | [0] 2.8 SERVICE ENTRANCE AVAILABLE FAULT CURRENT LABEL Provide label on exterior of switchboards used as servic...<br>[1] 2.9 MIMIC BUS LABELING Provide a mimic bus on the front of the equipment to diagrammatically show the inter... | [1] "2.9 MIMIC BUS LABELING Provide a mimic bus on the front of the equi..." | Not service equipment; keep mimic bus. |
| 95 | 3.1 INSTALLATION | [0] 3.2 GROUNDING NFPA 70 and IEEE C2, except that grounds and grounding systems with a resistance to solid ear... | [0] "3.2 GROUNDING NFPA 70 and IEEE C2, except that grounds and groundin..." | Keep grounding paragraph. |
| 96 | 3.2 GROUNDING | [0] 25<br>[1] _____ | text: "5" | 5 ohms (data center). |
| 97 | 3.5 FIELD QUALITY CONTROL | [0] Submit request for settings of breakers to the Contracting Officer after approval of switchboard and at lea...<br>[1] Submit Required Settings of breakers to the Contracting Officer after approval of switchboard and at least... | [1] "Submit Required Settings of breakers to the Contracting Officer aft..." | Required Settings (see 1.4). |
| 98 | 3.5.1.1 Switchboard Assemblies | [0] fuse and | (deleted) | No power fuses. |
| 99 | 3.5.1.1 Switchboard Assemblies | [0] (7) Verify that current transformer ratios correspond to approved shop drawings. | [0] "(7) Verify that current transformer ratios correspond to approved s..." | Keep. |
| 100 | 3.5.1.1 Switchboard Assemblies | [0] and operation | [0] "and operation" | Keep. |
| 101 | 3.5.1.1 Switchboard Assemblies | [0] (6) Perform phasing check on double-ended switchboard to ensure correct bus phasing from each source.<br>[1] (7) Verify operation of switchboard heaters.<br>[2] 3.5.1.2 Circuit Breakers - Low Voltage - Power a. Visual and Mechanical Inspection (1) Compare nameplate da... | [1] "(7) Verify operation of switchboard heaters." | Single-ended switchboards; heaters provided. Delete power circuit breaker tests (none provided). |
| 102 | 3.5.1.3 Circuit Breakers | [0] Low Voltage - Insulated-Case<br>[1] and<br>[2] Low Voltage Molded Case with Solid State Trips | [0] "Low Voltage - Insulated-Case" + [1] "and" + [2] "Low Voltage Molded Case with Solid State Trips" | Both breaker types provided. |
| 103 | 3.5.1.3 Circuit Breakers | [0] (5) Determine short-time pickup and delay by primary current injection.<br>[1] (6) Determine ground-fault pickup and time delay by primary current injection.<br>[2] (7) Determine instantaneous pickup current by primary injection.<br>[3] (8) Verify correct operation of any auxiliary features such as trip and pickup indicators, zone interlockin... | [0] "(5) Determine short-time pickup and delay by primary current inject..." + [1] "(6) Determine ground-fault pickup and time delay by primary current..." + [2] "(7) Determine instantaneous pickup current by primary injection." + [3] "(8) Verify correct operation of any auxiliary features such as trip..." | Keep all. |
| 104 | 3.5.1.6 Grounding System | [0] 3.5.1.7 Cybersecurity Installation Certification Furnish a certification that control systems are installed... | (deleted) | No Section 25 05 11 in this project manual. |

## Paragraph renumbering after deletions

| UFGS | Project edition | Title |
|---|---|---|
| 2.2.3.2 | 2.2.3.1 | Insulated-Case Breaker |
| 2.2.3.3 | 2.2.3.2 | Molded-Case Circuit Breaker |
| 2.2.8 | 2.2.7 | Heaters |
| 2.2.9 | 2.2.8 | Terminal Boards |
| 2.2.10 | 2.2.9 | Wire Marking |
| 2.7 | 2.6 | ARC FLASH WARNING LABEL |
| 2.9 | 2.7 | MIMIC BUS LABELING |
| 3.5.1.3 | 3.5.1.2 | Circuit Breakers - Low Voltage Insulated-Case and Molded Case with Solid State Trips |
| 3.5.1.4 | 3.5.1.3 | Current Transformers |
| 3.5.1.5 | 3.5.1.4 | Metering and Instrumentation |
| 3.5.1.6 | 3.5.1.5 | Grounding System |

## References removed (not cited in the project edition)

- ASHRAE 90.1 - IP
- ASTM A123/A123M
- ASTM A153/A153M
- ASTM A240/A240M
- ASTM A653/A653M
- ASTM D149
- IEEE C37.13
- IEEE C57.12.28
- IEEE C57.12.29
- IEEE C57.13
- UL 198M
- UL 4248-1
- UL 4248-12
