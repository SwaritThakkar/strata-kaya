"""Project Bravo (held out): a fictional hospital central utility plant (CUP) expansion, 4-day sim.

Different building type, room/tag naming, vendors, roles and wording from alpha. Used to measure the
engine untuned. Manufacturer / model values are real; see data/projects/bravo/SOURCES.md.
"""

from __future__ import annotations

PROJECT = {
    "id": "bravo",
    "name": "St. Brendan RMC - Central Utility Plant Expansion",
    "site_address": "1800 Wexford Prairie Drive, Larch Falls, MN 55999 (fictional)",
    "timezone": "America/Chicago",
    "sim_start": "2027-05-10T06:30:00-05:00",
    "sim_end": "2027-05-13T17:00:00-05:00",
    "owner": "St. Brendan Health System (fictional)",
    "general_contractor": "Northline Mechanical-Electrical (fictional)",
}
TZ = "-05:00"

LEVELS = [
    {"id": "B1", "name": "Basement - Chiller Hall & Pumps", "sheet": "MB-101", "title": "CUP BASEMENT MECHANICAL PLAN"},
    {"id": "L1", "name": "Ground - Generators & Essential Electrical", "sheet": "EL-101", "title": "CUP GROUND FLOOR POWER PLAN"},
    {"id": "R1", "name": "Roof - Air Handler Platforms", "sheet": "MR-201", "title": "CUP ROOF MECHANICAL PLAN"},
    {"id": "SITE", "name": "Site - Staging & East Gate", "sheet": "CS-001", "title": "CUP SITE STAGING PLAN"},
]

ROOMS = [
    ("CUP-B1-104", "B1", "Chiller Hall", "room", ("A", "E", 1, 5)),
    ("CUP-B1-106", "B1", "Pump Room", "room", ("E", "G", 1, 5)),
    ("CUP-L1-112", "L1", "Generator Room", "room", ("A", "D", 1, 5)),
    ("CUP-L1-114", "L1", "Essential Electrical Room", "room", ("D", "F", 1, 4)),
    ("CUP-L1-120", "L1", "Receiving Dock", "room", ("F", "H", 1, 4)),
    ("CUP-R1-201", "R1", "Roof AHU Platform North", "yard", ("A", "H", 1, 3)),
    ("CUP-R1-202", "R1", "Roof AHU Platform South", "yard", ("A", "H", 4, 6)),
    ("SITE-STG-2", "SITE", "Staging Area 2", "laydown", ("A", "D", 5, 8)),
    ("SITE-GATE-E", "SITE", "East Service Gate", "gate", ("F", "H", 6, 8)),
]
CONTEXT = [
    ("B1", "SERVICE CORRIDOR", ("A", "G", 5, 6), "corridor"),
    ("L1", "STAIR / ELEV", ("D", "E", 4, 5), "stair"),
    ("R1", "ROOF WALKWAY", ("A", "H", 3, 4), "corridor"),
    ("SITE", "CUP BUILDING", ("A", "F", 1, 4), "building"),
    ("SITE", "SERVICE DRIVE", ("D", "F", 6, 8), "road"),
]
DOORS = [
    ("CUP-B1-104", "S", 0.3), ("CUP-B1-106", "W", 0.7), ("CUP-B1-106", "S", 0.5),
    ("CUP-L1-112", "E", 0.8), ("CUP-L1-114", "S", 0.3), ("CUP-L1-120", "S", 0.6),
    ("SITE-STG-2", "E", 0.5), ("SITE-GATE-E", "W", 0.5),
]

CHLR = {"type": "chiller", "manufacturer": "Carrier", "model": "AquaEdge 19DV",
        "attributes": {"capacity_tons": 650, "refrigerant": "R-1233zd(E)", "voltage": "480V/3ph/60Hz"}}
PMP = {"type": "pump", "manufacturer": "Armstrong", "model": "Design Envelope 4300 vertical in-line",
       "attributes": {"flow_gpm": 1300, "head_ft": 85, "motor_hp": 40, "voltage": "460V", "service": "chilled water"}}
EPG = {"type": "generator", "manufacturer": "Cummins", "model": "C1000 D6 series diesel generator set",
       "attributes": {"standby_kw": 1000, "standby_kva": 1250, "voltage": "480Y/277V", "frequency_hz": 60, "fuel": "diesel"}}
OTPC = {"type": "ats", "manufacturer": "Cummins", "model": "OTPC transfer switch",
        "attributes": {"voltage": "480V", "poles": 4, "transition": "open"}}
AHU = {"type": "ahu", "manufacturer": "Daikin Applied", "model": "Skyline outdoor air handler",
       "attributes": {"airflow_cfm": 18000, "voltage": "460V/3ph/60Hz", "coil": "chilled water"}}


def _ats(amps: int, branch: str) -> dict:
    return {**OTPC, "attributes": {**OTPC["attributes"], "amps": amps, "nfpa99_branch": branch}}


EQUIPMENT = [
    ("CHLR-B1-01", CHLR, "CUP-B1-104", (1.0, 2.3), "PO-7712-01", 1, "ACT-110"),
    ("CHLR-B1-02", CHLR, "CUP-B1-104", (2.9, 2.3), "PO-7712-01", 1, "ACT-120"),
    ("PMP-B1-01", PMP, "CUP-B1-106", (4.5, 1.9), "PO-7712-04", 1, "ACT-210"),
    ("PMP-B1-02", PMP, "CUP-B1-106", (5.4, 1.9), "PO-7712-04", 1, "ACT-210"),
    ("PMP-B1-03", PMP, "CUP-B1-106", (4.5, 3.2), "PO-7712-04", 1, "ACT-210"),
    ("PMP-B1-04", PMP, "CUP-B1-106", (5.4, 3.2), "PO-7712-04", 1, "ACT-210"),
    ("EPG-L1-01", EPG, "CUP-L1-112", (0.9, 2.3), "PO-7712-06", 1, "ACT-310"),
    ("EPG-L1-02", EPG, "CUP-L1-112", (2.1, 2.3), "PO-7712-06", 1, "ACT-310"),
    ("ATS-LS-1", _ats(600, "life safety"), "CUP-L1-114", (3.4, 1.9), "PO-7712-07", 1, "ACT-410"),
    ("ATS-CR-1", _ats(800, "critical"), "CUP-L1-114", (4.0, 1.9), "PO-7712-07", 1, "ACT-410"),
    ("ATS-EQ-1", _ats(1200, "equipment"), "CUP-L1-114", (4.6, 1.9), "PO-7712-07", 1, "ACT-410"),
    ("AHU-R1-01", AHU, "CUP-R1-201", (1.2, 1.9), "PO-7712-09", 1, "ACT-510"),
    ("AHU-R1-02", AHU, "CUP-R1-201", (3.5, 1.9), "PO-7712-09", 1, "ACT-510"),
    ("AHU-R1-03", AHU, "CUP-R1-201", (5.8, 1.9), "PO-7712-09", 1, "ACT-510"),
]

SUBMITTALS = {
    "CHLR-B1-01": ("SD-236416-A", 1, "approved", "2027-01-22"),
    "CHLR-B1-02": ("SD-236416-B", 1, "approved", "2027-01-22"),
    "PMP-B1-01": ("SD-232123-A", 0, "approved", "2027-02-10"),
    "PMP-B1-02": ("SD-232123-B", 0, "approved", "2027-02-10"),
    "PMP-B1-03": ("SD-232123-C", 0, "approved", "2027-02-10"),
    "PMP-B1-04": ("SD-232123-D", 0, "approved", "2027-02-10"),
    "EPG-L1-01": ("SD-263213-A", 0, "approved", "2027-01-15"),
    "EPG-L1-02": ("SD-263213-B", 0, "approved", "2027-01-15"),
    "ATS-LS-1": ("SD-263600-A", 0, "approved", "2027-03-02"),
    "ATS-CR-1": ("SD-263600-B", 1, "pending", "2027-05-04"),
    "ATS-EQ-1": ("SD-263600-C", 0, "approved_as_noted", "2027-03-02"),
    "AHU-R1-01": ("SD-237323-A", 0, "approved", "2027-02-26"),
    "AHU-R1-02": ("SD-237323-B", 0, "approved", "2027-02-26"),
    "AHU-R1-03": ("SD-237323-C", 0, "approved", "2027-02-26"),
}
SUBMITTAL_NOTES = {
    "ATS-CR-1": {"review_comment": "Resubmitted with revised withstand rating; under engineer review."},
    "ATS-EQ-1": {"review_comment": "Add auxiliary contact for BAS monitoring."},
}

PO_LINES = [
    ("PO-7712-01", 1, "Carrier Corporation", "Water-cooled centrifugal chiller 650 tons, R-1233zd(E), 480V", "Carrier", "AquaEdge 19DV", 2, "ea", ["CHLR-B1-01", "CHLR-B1-02"], "2027-05-03", "delivered"),
    ("PO-7712-04", 1, "Armstrong Fluid Technology", "Vertical in-line pump 1300 gpm @ 85 ft, integrated controls", "Armstrong", "Design Envelope 4300 vertical in-line", 4, "ea", ["PMP-B1-01", "PMP-B1-02", "PMP-B1-03", "PMP-B1-04"], "2027-05-10", "open"),
    ("PO-7712-06", 1, "Cummins Inc.", "Diesel generator set 1000 kW standby, 480Y/277V, 60 Hz", "Cummins", "C1000 D6 series diesel generator set", 2, "ea", ["EPG-L1-01", "EPG-L1-02"], "2027-05-05", "delivered"),
    ("PO-7712-07", 1, "Cummins Inc.", "Automatic transfer switch, open transition, 4-pole, 480V (NFPA 99 branches)", "Cummins", "OTPC transfer switch", 3, "ea", ["ATS-LS-1", "ATS-CR-1", "ATS-EQ-1"], "2027-05-06", "delivered"),
    ("PO-7712-09", 1, "Daikin Applied", "Outdoor air handling unit 18,000 cfm, chilled-water coil", "Daikin Applied", "Skyline outdoor air handler", 3, "ea", ["AHU-R1-01", "AHU-R1-02", "AHU-R1-03"], "2027-05-11", "open"),
]

SCHEDULE = [
    ("ACT-100", "Chiller hall housekeeping pads and inertia bases", "CUP-B1-104", "2027-03-15", "2027-04-09", [], "complete"),
    ("ACT-110", "Set CHLR-B1-01", "CUP-B1-104", "2027-05-04", "2027-05-06", ["ACT-100"], "in_progress"),
    ("ACT-120", "Set CHLR-B1-02", "CUP-B1-104", "2027-05-05", "2027-05-07", ["ACT-100"], "complete"),
    ("ACT-200", "Pump room ready", "CUP-B1-106", "2027-03-15", "2027-04-02", [], "complete"),
    ("ACT-210", "Set chilled water pumps PMP-B1-01..04", "CUP-B1-106", "2027-05-10", "2027-05-14", ["ACT-200"], "in_progress"),
    ("ACT-300", "Generator room ready (exhaust, fuel piping)", "CUP-L1-112", "2027-03-01", "2027-04-23", [], "complete"),
    ("ACT-310", "Set EPG-L1-01 / EPG-L1-02", "CUP-L1-112", "2027-05-05", "2027-05-12", ["ACT-300"], "in_progress"),
    ("ACT-400", "Essential electrical room ready", "CUP-L1-114", "2027-03-01", "2027-04-16", [], "complete"),
    ("ACT-410", "Set transfer switches", "CUP-L1-114", "2027-05-06", "2027-05-13", ["ACT-400"], "in_progress"),
    ("ACT-500", "Roof curbs north platform", "CUP-R1-201", "2027-04-05", "2027-04-30", [], "complete"),
    ("ACT-501", "Roof curbs south platform (future AHU-R1-04/05)", "CUP-R1-202", "2027-04-05", "2027-04-30", [], "complete"),
    ("ACT-510", "Crane-set AHU-R1-01..03 on north platform", "CUP-R1-201", "2027-05-12", "2027-05-12", ["ACT-500"], "not_started"),
]

DELIVERIES = [
    ("DLV-5101", "PO-7712-01", "2027-05-03", "SITE-GATE-E", "received"),
    ("DLV-5102", "PO-7712-04", "2027-05-10", "SITE-GATE-E", "expected"),
    ("DLV-5103", "PO-7712-06", "2027-05-05", "SITE-GATE-E", "received"),
    ("DLV-5104", "PO-7712-07", "2027-05-06", "SITE-GATE-E", "received"),
    ("DLV-5105", "PO-7712-09", "2027-05-11", "SITE-GATE-E", "expected"),
]

ROLES = {
    "facilities_manager": {"voice": "Aman", "rate": 168},
    "controls_tech": {"voice": "Tara", "rate": 174},
}

C = []


def cap(cid, t, kind, file, device, hint, src, note, make, findings=(), links=()):
    C.append({
        "capture_id": cid, "sim_time": f"2027-05-{t}{TZ}", "kind": kind, "file": file, "device_id": device,
        "location_hint": hint, "hint_source": src if hint else None, "note": note,
        "make": make, "findings": list(findings), "links": list(links),
    })


cap("cap_b01", "10T07:30:00", "slip", "captures/0510/PXL_0510_0730.jpg", "tab-recv-02", "SITE-GATE-E", "qr_door_tag", "pumps in",
    {"doc": "packing_list", "vendor": "Armstrong Fluid Technology", "doc_no": "PS 48-221907", "po": "PO-7712-04", "date": "05/10/2027",
     "carrier": "Averitt Express", "surface": "dock2", "lines": [
         ("1", "Design Envelope 4300 VIL pump  TAG PMP-B1-01", "1", "1"), ("1", "Design Envelope 4300 VIL pump  TAG PMP-B1-02", "1", "1"),
         ("1", "Design Envelope 4300 VIL pump  TAG PMP-B1-03", "1", "1"), ("1", "Design Envelope 4300 VIL pump  TAG PMP-B1-04", "1", "1")],
     "received_note": "4 skids, all good"},
    links=[("PMP-B1-01", "PMP-B1-01"), ("PMP-B1-02", "PMP-B1-02"), ("PMP-B1-03", "PMP-B1-03"), ("PMP-B1-04", "PMP-B1-04")])
cap("cap_b02", "10T09:15:00", "nameplate", "captures/0510/PXL_0510_0915.jpg", "phone-fm-01", "CUP-B1-104", "qr_door_tag", None,
    {"bg": "chiller_brisbane", "crop": (0.05, 0.05, 0.95, 0.95),
     "nameplate": {"tag": "CHLR-B1-01", "mfr": "CARRIER", "lines": ["AQUAEDGE 19DV  WATER-COOLED", "650 TONS  R-1233zd(E)", "480V-3-60   MCA 612 A", "SER 2627Q84011"], "at": (0.30, 0.62), "w": 0.30}},
    findings=[("VERIFIED_MATCH", "CHLR-B1-01", "CUP-B1-104", "set in the chiller hall as drawn, approved submittal")],
    links=[("CHLR-B1-01", "CHLR-B1-01")])
cap("cap_b03", "10T11:40:00", "photo", "captures/0510/PXL_0510_1140.jpg", "phone-fm-01", None, None, "crate by the dock",
    {"bg": "dock2", "crop": (0.0, 0.15, 1.0, 1.0),
     "labels": [{"kind": "crate", "lines": ["CARRIER", "AQUAEDGE 19DV CHILLER", "UNIT CHLR-B1-02", "PO 7712-01"], "at": (0.55, 0.62), "w": 0.24, "rot": -2}],
     "signs": [{"text": "STAGING 2", "sub": "SITE-STG-2", "at": (0.16, 0.30), "w": 0.17}]},
    findings=[("STALE_RECORD", "CHLR-B1-02", "SITE-STG-2", "schedule ACT-120 'Set CHLR-B1-02' marked complete, but the chiller is still crated in Staging Area 2")],
    links=[("CHLR-B1-02", "CHLR-B1-02")])
cap("cap_b04", "10T14:05:00", "voice", "captures/0510/REC_0510_1405.wav", "phone-fm-01", None, None, None,
    {"speaker": "facilities_manager", "text": "Note for the file, Monday afternoon. The roof curb on the north platform for the third Skyline unit came in four inches short. We agreed with the owner's rep: A H U, R one, oh three goes on the south platform instead. The south curb is already flashed. Somebody please get this into the drawings."},
    links=[("A H U, R one, oh three", "AHU-R1-03"), ("the third Skyline unit", "AHU-R1-03")])
cap("cap_b05", "11T08:20:00", "nameplate", "captures/0511/PXL_0511_0820.jpg", "phone-ct-04", "CUP-L1-112", "ble_beacon", None,
    {"bg": "gen_hospital", "crop": (0.0, 0.05, 0.80, 1.0),
     "nameplate": {"tag": "EPG-L1-02", "mfr": "CUMMINS", "lines": ["DIESEL GENERATOR SET", "1000 kW STANDBY", "400/230 V  3 PH  50 Hz", "SER K27E449102"], "at": (0.30, 0.42), "w": 0.30}},
    findings=[("SPEC_MISMATCH", "EPG-L1-02", "CUP-L1-112", "nameplate 400/230 V 50 Hz vs approved SD-263213-B / PO-7712-06 480Y/277V 60 Hz")],
    links=[("EPG-L1-02", "EPG-L1-02")])
cap("cap_b06", "11T10:10:00", "photo", "captures/0511/PXL_0511_1010.jpg", "phone-ct-04", "CUP-L1-114", "qr_door_tag", None,
    {"bg": "ats_cummins", "crop": (0.0, 0.0, 1.0, 1.0),
     "labels": [{"kind": "label", "lines": ["ATS-CR-1", "CRITICAL BRANCH  800A"], "at": (0.62, 0.15), "w": 0.30, "rot": 0}]},
    findings=[("INSTALL_BEFORE_APPROVAL", "ATS-CR-1", "CUP-L1-114", "SD-263600-B still pending but ATS-CR-1 is installed and wired")],
    links=[("ATS-CR-1", "ATS-CR-1")])
cap("cap_b07", "11T13:30:00", "slip", "captures/0511/PXL_0511_1330.jpg", "tab-recv-02", "SITE-GATE-E", "qr_door_tag", None,
    {"doc": "bol", "vendor": "Daikin Applied", "doc_no": "BOL 7741-55820", "po": "PO-7712-09", "date": "05/11/2027",
     "carrier": "Lowboy - Daikin dedicated", "surface": "dock2", "lines": [
         ("1", "Skyline outdoor air handler  UNIT AHU-R1-01", "1", "1"), ("1", "Skyline outdoor air handler  UNIT AHU-R1-02", "1", "1"),
         ("1", "Skyline outdoor air handler  UNIT AHU-R1-03", "1", "1"), ("2", "Energy recovery wheel section  UNIT ERW-R1-04", "-", "1")],
     "received_note": "3 AHUs + 1 extra wheel section?? not on our PO"},
    findings=[("UNMATCHED_ITEM", None, "SITE-GATE-E", "BOL line 2: energy recovery wheel section ERW-R1-04 - no such tag or PO line; AHU lines match PO-7712-09")],
    links=[("AHU-R1-01", "AHU-R1-01"), ("AHU-R1-02", "AHU-R1-02"), ("AHU-R1-03", "AHU-R1-03"), ("ERW-R1-04", None)])
cap("cap_b08", "12T09:00:00", "photo", "captures/0512/PXL_0512_0900.jpg", "phone-fm-01", "CUP-R1-202", "ble_beacon", "crane day",
    {"bg": "rtu_roof", "crop": (0.0, 0.10, 1.0, 1.0),
     "labels": [{"kind": "label", "lines": ["AHU-R1-03", "DAIKIN SKYLINE 18,000 CFM"], "at": (0.42, 0.58), "w": 0.26, "rot": 0}],
     "signs": [{"text": "ROOF SOUTH", "sub": "CUP-R1-202", "at": (0.85, 0.12), "w": 0.16}]},
    findings=[("DECISION_NOT_IN_SYSTEM", "AHU-R1-03", "CUP-R1-202", "drawing MR-201 and ACT-510 put AHU-R1-03 on the north platform; the 5/10 voice decision moved it south; not yet in drawings -> RFI")],
    links=[("AHU-R1-03", "AHU-R1-03")])
cap("cap_b09", "12T10:30:00", "photo", "captures/0512/PXL_0512_1030.jpg", "phone-fm-01", "CUP-R1-201", "qr_door_tag", None,
    {"bg": "rtu_roof", "crop": (0.20, 0.0, 1.0, 0.85),
     "labels": [{"kind": "label", "lines": ["AHU-R1-01", "DAIKIN SKYLINE 18,000 CFM"], "at": (0.45, 0.55), "w": 0.26, "rot": 0}]},
    findings=[("VERIFIED_MATCH", "AHU-R1-01", "CUP-R1-201", "north platform as drawn")],
    links=[("AHU-R1-01", "AHU-R1-01")])
cap("cap_b10", "12T13:45:00", "photo", "captures/0512/PXL_0512_1345.jpg", "phone-ct-04", "CUP-B1-106", "ble_beacon", None,
    {"bg": "pumps", "crop": (0.30, 0.45, 1.0, 1.0),
     "labels": [{"kind": "label", "lines": ["PMP-B1-03", "CHW PUMP 1300 GPM"], "at": (0.62, 0.30), "w": 0.26, "rot": 0}],
     "signs": [{"text": "CUP-B1-104", "sub": "CHILLER HALL", "at": (0.18, 0.14), "w": 0.18}]},
    findings=[("WRONG_LOCATION", "PMP-B1-03", "CUP-B1-104", "BLE hint says CUP-B1-106 (beacon through the wall); sign in frame shows CUP-B1-104. PMP-B1-03 belongs in the pump room; no decision covers it")],
    links=[("PMP-B1-03", "PMP-B1-03")])
cap("cap_b11", "13T07:50:00", "voice", "captures/0513/REC_0513_0750.wav", "phone-ct-04", None, None, None,
    {"speaker": "controls_tech", "text": "Thursday, ten to eight. One of the Cummins transfer switches in the essential electrical room is chattering on the weekly test. I did not get the tag number, sorry. Can someone from Cummins look at it before the afternoon test."},
    findings=[("AMBIGUOUS_IDENTITY", None, "CUP-L1-114", "three Cummins OTPC switches in CUP-L1-114 (ATS-LS-1 / ATS-CR-1 / ATS-EQ-1); no tag given")])
cap("cap_b12", "13T11:00:00", "nameplate", "captures/0513/PXL_0513_1100.jpg", "phone-fm-01", "CUP-B1-104", "qr_door_tag", None,
    {"bg": "chiller_brisbane", "crop": (0.0, 0.20, 0.80, 1.0),
     "nameplate": {"tag": "CHLR-B1-02", "mfr": "CARRIER", "lines": ["AQUAEDGE 19DV  WATER-COOLED", "650 TONS  R-1233zd(E)", "480V-3-60   MCA 612 A", "SER 2627Q84017"], "at": (0.62, 0.40), "w": 0.30}},
    findings=[("VERIFIED_MATCH", "CHLR-B1-02", "CUP-B1-104", "now set in the chiller hall (the 5/10 stale record is true again)")],
    links=[("CHLR-B1-02", "CHLR-B1-02")])

CAPTURES = C
EXTRA_PRODUCTS: list = []
VOICE_DECISIONS = {
    "cap_b04": {"id": "BD1", "subject_tag": "AHU-R1-03", "change": "relocate", "from_room_id": "CUP-R1-201",
                "to_room_id": "CUP-R1-202", "by_role": "facilities_manager"},
}
WHITEBOARDS: dict = {}

QUERIES = [
    {"query_tool": "where_is", "args": {"query": "CHLR-B1-02", "as_of": "2027-05-10T18:00:00-05:00"},
     "expected": {"code": "LOCATED", "entity_tag": "CHLR-B1-02", "room_id": "SITE-STG-2", "evidence_capture_ids": ["cap_b03"]}},
    {"query_tool": "where_is", "args": {"query": "CHLR-B1-02", "as_of": "2027-05-13T17:00:00-05:00"},
     "expected": {"code": "LOCATED", "entity_tag": "CHLR-B1-02", "room_id": "CUP-B1-104", "evidence_capture_ids": ["cap_b12"],
                  "history_room_ids": ["SITE-STG-2", "CUP-B1-104"]}},
    {"query_tool": "where_is", "args": {"query": "AHU-R1-03", "as_of": "2027-05-13T17:00:00-05:00"},
     "expected": {"code": "LOCATED", "entity_tag": "AHU-R1-03", "room_id": "CUP-R1-202", "evidence_capture_ids": ["cap_b08"]}},
    {"query_tool": "where_is", "args": {"query": "ERW-R1-04", "as_of": "2027-05-13T17:00:00-05:00"},
     "expected": {"status": "no_match", "note": "only seen as an unmatched BOL line (cap_b07); not a project entity"}},
    {"query_tool": "what_was_decided", "args": {"topic": "AHU-R1-03"},
     "expected": {"decisions": [{"subject_tag": "AHU-R1-03", "change": "relocate", "from_room_id": "CUP-R1-201", "to_room_id": "CUP-R1-202",
                                 "by_role": "facilities_manager", "capture_id": "cap_b04", "active": True}]}},
    {"query_tool": "verify_location", "args": {"room_id": "CUP-B1-104", "as_of": "2027-05-12T18:00:00-05:00"},
     "expected": {"finding_codes": ["VERIFIED_MATCH", "WRONG_LOCATION"], "subject_tags": ["CHLR-B1-01", "PMP-B1-03"]}},
    {"query_tool": "verify_location", "args": {"room_id": "CUP-R1-202", "as_of": "2027-05-12T18:00:00-05:00"},
     "expected": {"finding_codes": ["DECISION_NOT_IN_SYSTEM"], "subject_tags": ["AHU-R1-03"], "not_codes": ["WRONG_LOCATION"]}},
    {"query_tool": "site_snapshot", "args": {"as_of": "2027-05-11T18:00:00-05:00", "room_id": "CUP-R1-202"},
     "expected": {"observed_equipment_tags": []}},
]
