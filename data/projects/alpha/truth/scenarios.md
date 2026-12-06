# Project Alpha: the 10-day story (answer key, human-readable)

Fictional hyperscale data center, Building 1. Sim time 2027-03-01 07:00 to 2027-03-10 18:00, America/New_York (EST, UTC-05:00 all ten days). 35 captures. The demo video follows this story day by day.

Roles are synthetic (`superintendent`, `mep_coordinator`, `electrical_foreman`, `mechanical_foreman`, `warehouse_lead`, `project_engineer`). Every voice is macOS `say`. No real people appear in any photo.

## Scoring conventions used in the answer keys

- **A finding is keyed to the first capture that makes it provable.** Later captures that see the same thing again (cap_030 video re-seeing CRAH-101-03, cap_035 re-seeing CH-4B) expect **no new finding**. A stable-id engine should dedupe them.
- **VERIFIED_MATCH** is expected only where an image shows a readable tag together with a readable location (hint, door sign or narration), and everything agrees: room (or an active decision), approved / approved_as_noted submittal, and attributes. Slips that match their PO line, and voice notes that only mention items, expect no finding.
- `approved_as_noted` counts as approved.
- Shipment findings (SHORT / OVER) on bulk lines or identical units use `subject_tag: null`. The PO line is named in `notes`.
- `expected_links` lists the mentions an engine should resolve. `entity_tag: null` means the mention must stay UNMATCHED. Mentions that are ambiguous by design (for example "PDU-2?") are left out of the links file and covered by the AMBIGUOUS_IDENTITY finding instead.
- LOCATED is checked through `expected_queries.jsonl` (`where_is`), not through `expected_findings.jsonl`.
- Location truth always means the real room. The BLE hint on cap_026 is deliberately wrong.

## Cast of equipment (33 tags)

| Area | Tags | Real product (see SOURCES.md) |
|---|---|---|
| L4 chiller plant 401 / 402 | CH-4A (401), CH-4B, CH-4C (402) | Trane CenTraVac CVHF, 1000 t |
| L3 pump room 301 | P-CHW-1/2, P-CW-1/2 | Bell & Gossett Series e-1510 |
| L1 MV room 110 | SWGR-MV-1 | ABB SafeGear 15 kV |
| L1 main electrical 111 | SWBD-1A/1B, ATS-1/2 | Eaton Pow-R-Line Xpert, ASCO 7000 |
| L1 data halls 101 / 102 | CRAH-101-01..03, CRAH-102-01..03, PDU-1A/1B (101), PDU-2A/2B (102), BUS-1A/1B | Vertiv Liebert CW CW114, Liebert PPC 500 kVA, Eaton Pow-R-Way III |
| L2 UPS / battery | UPS-2A (201), UPS-2B (202), BATT-2A (203), BATT-2B (204) | Schneider Galaxy VX 1250 kW, Galaxy Li-ion cabinet |
| Site yards | GEN-01/02/03, TX-1/TX-2 | Caterpillar 3516C 2500 ekW, Eaton Cooper Power pad-mount 3000 kVA |

Deliberate look-alikes: six identical CRAHs, PDU-2A vs PDU-2B side by side, and three identical Trane chillers ("the big Trane unit").

## Day by day

### Day 1, Mon 1 Mar: warehouse and first deliveries
- **cap_001** photo, off-site warehouse bay 02 (QR hint): Trane crate labelled CH-4B. → LOCATED at WH-BAY-02 (query).
- **cap_002** voice, warehouse_lead: both CenTraVac crates (4A, 4B) are in bay two, 4C is still at the factory. No finding.
- **cap_003** packing list, Gate 1: Eaton SWBD-1A and SWBD-1B, 2 of 2. **Negative**: no finding.
- **cap_004** nameplate GEN-01 in the generator yard (BLE). → **VERIFIED_MATCH** GEN-01.

### Day 2, Tue 2 Mar: a bad delivery, a partial one, an orphan crate, and a spoken decision
- **cap_005** Vertiv bill of lading, PO-30119 (6 CRAHs, one shipment planned): the receiver wrote "RECEIVED 5 - ONE SHORT", and glare covers part of the form. → **SHORT_SHIPMENT** (subject null).
- **cap_006** photo at loading dock 120: CRAH-102-02 with a crushed side panel and a red OS&D hold tag. → **DAMAGED_ON_ARRIVAL** CRAH-102-02.
- **cap_007** voice, superintendent (**decision D1**): "the second PDU, PDU-2B, we'll land it in data hall 101 for now, by column C-4". Nothing is observed yet, so no finding.
- **cap_008** Vertiv packing list PO-30121, "PARTIAL SHIPMENT 1 OF 2", PDU-1A and PDU-1B. There are two delivery rows (DEL-0409 / DEL-0410). **Negative**: an expected partial, not a short.
- **cap_009** photo, Laydown A (no hint, sign in frame): ABB ACH580 drive crate tagged VFD-CT-3 on "PO 30188". → **UNMATCHED_ITEM** (no such tag or PO).

### Day 3, Wed 3 Mar: installs check out, and one vague voice note
- **cap_010** UPS-2A nameplate in UPS Room A. → **VERIFIED_MATCH**.
- **cap_011** SWGR-MV-1 in room 110. No hint; the door sign gives the location. → **VERIFIED_MATCH**.
- **cap_012** ATS-1 nameplate. The submittal is approved_as_noted. → **VERIFIED_MATCH**. **Negative** for INSTALL_BEFORE_APPROVAL.
- **cap_013** voice, mechanical_foreman: "one of the Liebert units in data hall 101 is weeping ... didn't grab the tag". → **AMBIGUOUS_IDENTITY** (CRAH-101-01/02/03).

### Day 4, Thu 4 Mar: records go stale, CH-4B moves, the coordination walk
- **cap_014** photo in warehouse bay 03: the UPS-2B crate is still there, although DEL-0412 says "received" on 26 Feb and PO-30123#1 says "delivered". → **STALE_RECORD** UPS-2B.
- **cap_015** photo in Laydown A (BLE): the CH-4B crate is now on site. → LOCATED moves from WH-BAY-02 to SITE-LAYDOWN-A.
- **cap_016** meeting, about 3 minutes, 4 voices, with fillers and nicknames:
  - **D2** superintendent: "CH-4B sets in mechanical 302, level three, instead of 402" (L4-MECH-402 dunnage not released, RFI-0147). Nicknames: "the big Trane unit", "four B".
  - **D3** superintendent: "Scratch what we said Tuesday about the second PDU by the column ... PDU-2B stays in data hall 102, like the drawing." This **supersedes D1**. It is an explicit reversal by the same role, so it is not a conflict.
  - **D4** mep_coordinator: "the dented CRAH ... 102-02 ... send it back on an RMA, do not set it."
- **cap_017** Eaton packing list PO-30125: busway straight sections, 24 ordered, 26 shipped and counted. → **OVER_SHIPMENT** (subject null). Line 2 matches.

### Day 5, Fri 5 Mar: a conflict, another stale record, an early install
- **cap_018** voice, mechanical_foreman (**D5**): "we're keeping [102-02] ... set it in hall 102 on Monday. Not shipping it back." This contradicts D4: a different role, with no explicit override. → **CONFLICTING_DECISIONS** CRAH-102-02 (needs human).
- **cap_019** photo (no hint, "LAYDOWN A" sign): TX-1 nameplate on a unit sitting on cribbing in the laydown. Schedule A-1110 "Set TX-1 on pad" says complete. → **STALE_RECORD** TX-1.
- **cap_020** photo of room 111: SWBD-1B is set, but its submittal is revise_resubmit (65 vs 100 kAIC). → **INSTALL_BEFORE_APPROVAL** SWBD-1B.
- **cap_021** SWBD-1A nameplate. → **VERIFIED_MATCH**.

### Day 6, Sat 6 Mar: GEN-03 arrives early, TX-2 is the wrong size
- **cap_022** Caterpillar delivery ticket for GEN-03, 1 of 1. **Negative**.
- **cap_023** photo of the generator yard: GEN-03 set on pad 3, with a "PAD 3 - CURING" sign. Predecessor A-1010 is in_progress until 03-08. → **AREA_NOT_READY** GEN-03.
- **cap_024** TX-2 nameplate reads **2500 kVA**; the approved submittal and PO say 3000 kVA. → **SPEC_MISMATCH** TX-2.

### Day 7, Sun 7 Mar: the decision shows up on site
- **cap_025** nameplate photo in L3-MECH-302 (QR). Glare makes the tag read like **"CH-48"**, which resolves uniquely to CH-4B. The drawing has CH-4B in L4-MECH-402, but D2 moved it. → **DECISION_NOT_IN_SYSTEM** CH-4B: right on site, but drawing M-401/M-301, schedule A-1820 and the submittal are stale, so draft an RFI / CO. A stateless checker would wrongly say WRONG_LOCATION.
- **cap_026** photo in pump room 301. The **BLE hint says L3-MECH-302** (a beacon bleeding through the shared wall); the door sign in frame reads L3-MECH-301. P-CHW-1 is where it belongs. → **VERIFIED_MATCH** in L3-MECH-301. **Precision trap**: there must be no WRONG_LOCATION.

### Day 8, Mon 8 Mar: second PDU release, look-alikes
- **cap_027** Vertiv packing list "SHIPMENT 2 OF 2": PDU-2A and PDU-2B. **Negative**.
- **cap_028** photo in Data Hall 102: glare on the last character of the PDU label ("PDU-2?"). → **AMBIGUOUS_IDENTITY** (PDU-2A / PDU-2B).
- **cap_029** photo in Data Hall 102 (QR plus door sign): nameplate **CRAH-101-03**, a unit specified for hall 101. No decision covers it. → **WRONG_LOCATION** CRAH-101-03.

### Day 9, Tue 9 Mar: the site walk
- **cap_030** video, 88 s, 5 Ken-Burns segments with narration (timings in `truth/video_segments_cap_030.json`):
  1. generator yard: GEN-01/02 on pads, GEN-03 still behind barriers (re-observation)
  2. transformer yard: TX-1 now on its pad, 3000 kVA. → **VERIFIED_MATCH** TX-1 (the record is true again)
  3. room 111: switchboard 1A (re-observation)
  4. hall 102: "PDU two B ... where the drawing has it". → **VERIFIED_MATCH** PDU-2B. Because D3 reversed D1, this is neither WRONG_LOCATION nor DECISION_NOT_IN_SYSTEM.
  5. hall 102: CRAH-101-03 still in the wrong hall (re-observation, no new finding)
- **cap_031** photo in L4-MECH-401: CH-4A rigged in as drawn. → **VERIFIED_MATCH**.
- **cap_032** trailer whiteboard (3-week lookahead) repeats D2 / D3, marks CRAH-102-02 "RMA? / KEEP? -> ask PM", and gives the GEN-03 pad cure date. It corroborates; no new finding.

### Day 10, Wed 10 Mar: loose ends
- **cap_033** handwritten transfer note at warehouse bay 03: UPS-2B loaded for site. No finding.
- **cap_034** UPS-2B nameplate in UPS Room B. → **VERIFIED_MATCH**. where_is UPS-2B goes from WH-BAY-03 to L2-UPS-202.
- **cap_035** second, clean CH-4B nameplate photo in 302. This is the same item on a different day, so **no new finding** (DECISION_NOT_IN_SYSTEM already raised).

## How the graph changes (for the time slider)

| Day | Visible change |
|---|---|
| 1 | CH-4B / CH-4A appear in WH-BAY-02; GEN-01 verified |
| 2 | CRAH delivery short + damaged; D1 decision edge (PDU-2B → 101); VFD orphan in laydown |
| 3 | UPS-2A, SWGR-MV-1, ATS-1 go green; ambiguous CRAH leak |
| 4 | UPS-2B stale (warehouse); CH-4B moves to laydown; D2 / D3 / D4 decision edges, D3 invalidates D1 |
| 5 | D5 contradicts D4; TX-1 stale in laydown; SWBD-1B red (no approval) |
| 6 | GEN-03 on uncured pad; TX-2 spec mismatch |
| 7 | CH-4B appears in 302 (decision honoured, system stale); P-CHW-1 verified despite lying beacon |
| 8 | PDU look-alike; CRAH-101-03 in wrong hall |
| 9 | TX-1 green on its pad; PDU-2B green in 102; CH-4A green |
| 10 | UPS-2B green in 202 |

## Finding count

24 expected findings: 10 VERIFIED_MATCH, 2 STALE_RECORD, 2 AMBIGUOUS_IDENTITY, and one each of WRONG_LOCATION, DECISION_NOT_IN_SYSTEM, SPEC_MISMATCH, SHORT_SHIPMENT, OVER_SHIPMENT, DAMAGED_ON_ARRIVAL, UNMATCHED_ITEM, INSTALL_BEFORE_APPROVAL, AREA_NOT_READY and CONFLICTING_DECISIONS. LOCATED is tested by 9 `where_is` queries.
