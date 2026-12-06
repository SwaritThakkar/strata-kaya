# Project Bravo (held out): hospital CUP expansion, 4 days

Fictional St. Brendan RMC central utility plant. Sim time 2027-05-10 06:30 to 2027-05-13 17:00, America/Chicago (CDT, UTC-05:00). 12 captures. Alpha's scoring conventions apply unchanged (see `alpha/truth/scenarios.md`): a finding is keyed to the first capture that proves it, VERIFIED_MATCH needs a readable tag plus a location, and LOCATED is checked through `expected_queries.jsonl`.

The naming differs from alpha. Rooms are `CUP-<level>-<number>`, `SITE-STG-2` and `SITE-GATE-E`. Tags are `<TYPE>-<level>-<NN>` (CHLR-B1-01, PMP-B1-03, EPG-L1-02, AHU-R1-03), plus NFPA 99 branch switches (ATS-LS-1, ATS-CR-1, ATS-EQ-1). The vendors are Carrier, Armstrong, Cummins and Daikin Applied. The roles are `facilities_manager` and `controls_tech`.

| Capture | When | Kind | What it shows / says | Expected |
|---|---|---|---|---|
| cap_b01 | Mon 07:30 | slip | Armstrong packing list PO-7712-04, 4 of 4 pumps | none (negative) |
| cap_b02 | Mon 09:15 | nameplate | CHLR-B1-01 in the chiller hall | VERIFIED_MATCH CHLR-B1-01 |
| cap_b03 | Mon 11:40 | photo | CHLR-B1-02 still crated in Staging 2; ACT-120 says "set, complete" | STALE_RECORD CHLR-B1-02 @ SITE-STG-2 |
| cap_b04 | Mon 14:05 | voice | facilities_manager: the north curb is short, so AHU-R1-03 goes on the south platform | decision only |
| cap_b05 | Tue 08:20 | nameplate | EPG-L1-02 reads 400/230 V 50 Hz; approved 480Y/277 V 60 Hz | SPEC_MISMATCH EPG-L1-02 |
| cap_b06 | Tue 10:10 | photo | ATS-CR-1 installed; submittal pending | INSTALL_BEFORE_APPROVAL ATS-CR-1 |
| cap_b07 | Tue 13:30 | slip | Daikin BOL: AHU-R1-01/02/03 match, plus an extra "ERW-R1-04" wheel section | UNMATCHED_ITEM (null) @ SITE-GATE-E |
| cap_b08 | Wed 09:00 | photo | AHU-R1-03 on the south roof platform | DECISION_NOT_IN_SYSTEM AHU-R1-03 @ CUP-R1-202 |
| cap_b09 | Wed 10:30 | photo | AHU-R1-01 on the north platform | VERIFIED_MATCH AHU-R1-01 |
| cap_b10 | Wed 13:45 | photo | PMP-B1-03 in the chiller hall. The **BLE hint says CUP-B1-106 (wrong)**; the sign reads CUP-B1-104 | WRONG_LOCATION PMP-B1-03 @ CUP-B1-104 |
| cap_b11 | Thu 07:50 | voice | controls_tech: "one of the Cummins transfer switches ... chattering", no tag given | AMBIGUOUS_IDENTITY (null) @ CUP-L1-114 |
| cap_b12 | Thu 11:00 | nameplate | CHLR-B1-02 now set in the chiller hall | VERIFIED_MATCH CHLR-B1-02 |

Codes covered: VERIFIED_MATCH, STALE_RECORD, SPEC_MISMATCH, INSTALL_BEFORE_APPROVAL, UNMATCHED_ITEM, DECISION_NOT_IN_SYSTEM, WRONG_LOCATION, AMBIGUOUS_IDENTITY, and LOCATED (queries). Not covered on purpose: shipment-quantity codes, DAMAGED_ON_ARRIVAL, AREA_NOT_READY and CONFLICTING_DECISIONS.

Traps:
- cap_b10 has a beacon hint that points at the correct room for a pump that is actually in the wrong room. Trusting the hint hides the finding.
- In cap_b08, a system that ignores the cap_b04 voice decision would say WRONG_LOCATION.
- cap_b07 mixes matching lines with one orphan line. Only the orphan should be flagged.
- cap_b05 uses the real gen-room photo, which carries an unrelated "GENERATOR 8" placard. The tag comes from the nameplate.
