"""Project Alpha: a fictional hyperscale data center build (Building 1), 10-day sim.

This module is the single source for the alpha bundle: planned records, drawing layout,
captures (what each file shows / says) and the answer keys. Builders in build_planned.py and
render_media.py turn it into files. Manufacturer / model values are real products; see
data/projects/alpha/SOURCES.md for the datasheet each value was checked against.
"""

from __future__ import annotations

PROJECT = {
    "id": "alpha",
    "name": "Project Alpha - Hyperscale Data Center, Building 1",
    "site_address": "4100 Meridian Tech Parkway, Ashgrove Station, VA 20199 (fictional)",
    "timezone": "America/New_York",
    "sim_start": "2027-03-01T07:00:00-05:00",
    "sim_end": "2027-03-10T18:00:00-05:00",
    "owner": "Meridian Ridge Data Partners (fictional)",
    "general_contractor": "Ashgrove Builders JV (fictional)",
}
TZ = "-05:00"

# ------------------------------------------------------------------ sheets and rooms
# Grid: columns A..H at x = 140 + 150*i, rows 1..8 at y = 120 + 110*(r-1). Rooms are
# rectangles spanning grid lines: (col0, col1, row0, row1) using letters / row numbers.
LEVELS = [
    {"id": "L1", "name": "Level 1 - Data Halls & Electrical", "sheet": "A-101", "title": "LEVEL 1 FLOOR PLAN"},
    {"id": "L2", "name": "Level 2 - UPS & Battery Mezzanine", "sheet": "E-201", "title": "LEVEL 2 ELECTRICAL MEZZANINE PLAN"},
    {"id": "L3", "name": "Level 3 - Mechanical", "sheet": "M-301", "title": "LEVEL 3 MECHANICAL PLAN"},
    {"id": "L4", "name": "Level 4 - Chiller Plant", "sheet": "M-401", "title": "LEVEL 4 CHILLER PLANT PLAN"},
    {"id": "SITE", "name": "Site - Equipment Yards, Laydown & Gate", "sheet": "C-101", "title": "SITE LOGISTICS PLAN"},
    {"id": "WH", "name": "Off-site Warehouse (fictional)", "sheet": "W-101", "title": "OFF-SITE WAREHOUSE BAY PLAN"},
]

ROOMS = [
    # room_id, level, name, kind, span(c0,c1,r0,r1)
    ("L1-DH-101", "L1", "Data Hall 101", "room", ("A", "D", 1, 4)),
    ("L1-DH-102", "L1", "Data Hall 102", "room", ("A", "D", 4, 7)),
    ("L1-ELEC-110", "L1", "MV Switchgear Room 110", "room", ("D", "F", 1, 3)),
    ("L1-ELEC-111", "L1", "Main Electrical Room 111", "room", ("D", "F", 3, 5)),
    ("L1-DOCK-120", "L1", "Loading Dock 120", "room", ("F", "H", 1, 4)),
    ("L2-UPS-201", "L2", "UPS Room A 201", "room", ("A", "C", 1, 4)),
    ("L2-UPS-202", "L2", "UPS Room B 202", "room", ("C", "E", 1, 4)),
    ("L2-BATT-203", "L2", "Battery Room A 203", "room", ("A", "C", 4, 6)),
    ("L2-BATT-204", "L2", "Battery Room B 204", "room", ("C", "E", 4, 6)),
    ("L3-MECH-301", "L3", "Pump Room 301", "room", ("A", "D", 1, 5)),
    ("L3-MECH-302", "L3", "Mechanical Room 302", "room", ("D", "G", 1, 5)),
    ("L4-MECH-401", "L4", "Chiller Plant North 401", "room", ("A", "D", 1, 6)),
    ("L4-MECH-402", "L4", "Chiller Plant South 402", "room", ("D", "H", 1, 6)),
    ("SITE-YARD-GEN", "SITE", "Generator Yard", "yard", ("A", "D", 1, 4)),
    ("SITE-YARD-TX", "SITE", "Transformer Yard", "yard", ("D", "F", 1, 3)),
    ("SITE-LAYDOWN-A", "SITE", "Laydown Area A", "laydown", ("A", "D", 5, 8)),
    ("SITE-GATE-1", "SITE", "Gate 1", "gate", ("G", "H", 7, 8)),
    ("WH-BAY-01", "WH", "Warehouse Bay 01 (Receiving)", "warehouse", ("A", "C", 1, 6)),
    ("WH-BAY-02", "WH", "Warehouse Bay 02", "warehouse", ("C", "E", 1, 6)),
    ("WH-BAY-03", "WH", "Warehouse Bay 03", "warehouse", ("E", "G", 1, 6)),
]

# non-room context drawn on sheets: (level, label, span, style)
CONTEXT = [
    ("L1", "CORRIDOR", ("D", "H", 5, 6), "corridor"),
    ("L1", "STAIR 1", ("F", "G", 4, 5), "stair"),
    ("L2", "CORRIDOR", ("E", "F", 1, 6), "corridor"),
    ("L2", "OPEN TO BELOW", ("F", "H", 1, 4), "void"),
    ("L3", "SHAFT", ("G", "H", 1, 2), "shaft"),
    ("L3", "CORRIDOR", ("A", "G", 5, 6), "corridor"),
    ("L4", "CORRIDOR", ("A", "H", 6, 7), "corridor"),
    ("SITE", "BUILDING 1 FOOTPRINT", ("E", "H", 3, 6), "building"),
    ("SITE", "SITE ROAD", ("D", "G", 7, 8), "road"),
    ("WH", "TRUCK COURT / DOCK DOORS", ("A", "G", 6, 7), "road"),
]

# doors: (room_id, side 'N'|'S'|'E'|'W', position 0..1 along that wall)
DOORS = [
    ("L1-DH-101", "E", 0.5), ("L1-DH-102", "E", 0.7), ("L1-ELEC-110", "S", 0.3), ("L1-ELEC-111", "S", 0.6),
    ("L1-DOCK-120", "S", 0.3), ("L1-DOCK-120", "N", 0.5),
    ("L2-UPS-201", "S", 0.8), ("L2-UPS-202", "E", 0.5), ("L2-BATT-203", "E", 0.6), ("L2-BATT-204", "E", 0.5),
    ("L3-MECH-301", "S", 0.6), ("L3-MECH-302", "S", 0.4), ("L3-MECH-301", "E", 0.2),
    ("L4-MECH-401", "S", 0.5), ("L4-MECH-402", "S", 0.3),
    ("SITE-YARD-GEN", "S", 0.8), ("SITE-YARD-TX", "S", 0.5), ("SITE-LAYDOWN-A", "E", 0.8),
    ("WH-BAY-01", "S", 0.5), ("WH-BAY-02", "S", 0.5), ("WH-BAY-03", "S", 0.5),
]

# ------------------------------------------------------------------ equipment
# Real manufacturer / model (family) values; attributes inside published ranges.
CHILLER = {"type": "chiller", "manufacturer": "Trane", "model": "CenTraVac CVHF",
           "attributes": {"capacity_tons": 1000, "voltage": "4160V/3ph/60Hz", "refrigerant": "R-514A",
                          "compressor": "2-stage centrifugal", "chw_supply_f": 54, "chw_return_f": 66}}
GEN = {"type": "generator", "manufacturer": "Caterpillar", "model": "3516C",
       "attributes": {"standby_ekw": 2500, "prime_ekw": 2250, "voltage": "480Y/277V", "frequency_hz": 60,
                      "rpm": 1800, "fuel": "diesel", "emissions": "EPA Tier 2"}}
SWGR = {"type": "mv_switchgear", "manufacturer": "ABB", "model": "SafeGear",
        "attributes": {"voltage_kv": 15, "main_bus_a": 2000, "short_circuit_ka": 40, "arc_resistant": True,
                       "breaker": "ADVAC vacuum"}}
TX = {"type": "transformer", "manufacturer": "Eaton", "model": "Cooper Power series three-phase pad-mounted transformer",
      "attributes": {"kva": 3000, "primary_v": "13800 Delta", "secondary_v": "480Y/277", "fluid": "Envirotemp FR3",
                     "impedance_pct": 5.75}}
SWBD = {"type": "lv_switchboard", "manufacturer": "Eaton", "model": "Pow-R-Line Xpert",
        "attributes": {"main_bus_a": 4000, "voltage": "480Y/277V", "interrupting_kaic": 100}}
ATS = {"type": "ats", "manufacturer": "ASCO", "model": "7000 Series bypass-isolation transfer switch",
       "attributes": {"amps": 3000, "voltage": "480V", "poles": 4}}
CRAH = {"type": "crah", "manufacturer": "Vertiv", "model": "Liebert CW CW114",
        "attributes": {"net_sensible_kw": 115, "total_kw": 132, "airflow_cfm": 17300, "voltage": "460V/3ph/60Hz",
                       "airflow": "downflow", "fan": "EC plug", "weight_lb": 1925}}
PDU = {"type": "pdu", "manufacturer": "Vertiv", "model": "Liebert PPC",
       "attributes": {"kva": 500, "input_v": "480V", "output_v": "208/120V", "weight_lb": 5842}}
UPS = {"type": "ups", "manufacturer": "Schneider Electric", "model": "Galaxy VX",
       "attributes": {"kw": 1250, "voltage": "480V", "topology": "double conversion, eConversion"}}
BATT = {"type": "battery_cabinet", "manufacturer": "Schneider Electric",
        "model": "Galaxy Lithium-ion Battery Cabinet UL (LIBSESMG17UL)",
        "attributes": {"modules": 17, "module_kwh": 2.04, "chemistry": "Li-ion (Samsung SDI)"}}
BUS = {"type": "busway", "manufacturer": "Eaton", "model": "Pow-R-Way III",
       "attributes": {"amps": 2000, "voltage": "480V", "conductor": "Cu"}}
PUMP_CHW = {"type": "pump", "manufacturer": "Bell & Gossett", "model": "Series e-1510",
            "attributes": {"service": "chilled water", "flow_gpm": 1500, "head_ft": 90, "motor_hp": 50, "voltage": "460V"}}
PUMP_CW = {"type": "pump", "manufacturer": "Bell & Gossett", "model": "Series e-1510",
           "attributes": {"service": "condenser water", "flow_gpm": 1500, "head_ft": 70, "motor_hp": 40, "voltage": "460V"}}

# tag, base, room, (gx, gy) grid position of symbol centre (col index A=0, row number), po, line, activity
EQUIPMENT = [
    ("CH-4A", CHILLER, "L4-MECH-401", (1.5, 2.3), "PO-30111", 1, "A-1810"),
    ("CH-4B", CHILLER, "L4-MECH-402", (4.6, 2.3), "PO-30111", 1, "A-1820"),
    ("CH-4C", CHILLER, "L4-MECH-402", (4.6, 4.2), "PO-30111", 1, "A-1820"),
    ("GEN-01", GEN, "SITE-YARD-GEN", (0.6, 2.0), "PO-30112", 1, "A-1020"),
    ("GEN-02", GEN, "SITE-YARD-GEN", (1.5, 2.0), "PO-30112", 1, "A-1020"),
    ("GEN-03", GEN, "SITE-YARD-GEN", (2.4, 2.0), "PO-30112", 1, "A-1030"),
    ("SWGR-MV-1", SWGR, "L1-ELEC-110", (4.0, 1.9), "PO-30113", 1, "A-1210"),
    ("TX-1", TX, "SITE-YARD-TX", (3.6, 1.75), "PO-30114", 1, "A-1110"),
    ("TX-2", TX, "SITE-YARD-TX", (4.4, 1.75), "PO-30114", 1, "A-1120"),
    ("SWBD-1A", SWBD, "L1-ELEC-111", (3.6, 3.45), "PO-30117", 1, "A-1310"),
    ("SWBD-1B", SWBD, "L1-ELEC-111", (4.4, 3.45), "PO-30117", 1, "A-1310"),
    ("ATS-1", ATS, "L1-ELEC-111", (3.45, 4.1), "PO-30118", 1, "A-1320"),
    ("ATS-2", ATS, "L1-ELEC-111", (4.55, 4.1), "PO-30118", 1, "A-1320"),
    ("CRAH-101-01", CRAH, "L1-DH-101", (0.25, 1.6), "PO-30119", 1, "A-1410"),
    ("CRAH-101-02", CRAH, "L1-DH-101", (0.25, 2.5), "PO-30119", 1, "A-1410"),
    ("CRAH-101-03", CRAH, "L1-DH-101", (0.25, 3.4), "PO-30119", 1, "A-1410"),
    ("CRAH-102-01", CRAH, "L1-DH-102", (0.25, 4.6), "PO-30119", 1, "A-1510"),
    ("CRAH-102-02", CRAH, "L1-DH-102", (0.25, 5.5), "PO-30119", 1, "A-1510"),
    ("CRAH-102-03", CRAH, "L1-DH-102", (0.25, 6.4), "PO-30119", 1, "A-1510"),
    ("PDU-1A", PDU, "L1-DH-101", (1.9, 2.9), "PO-30121", 1, "A-1420"),
    ("PDU-1B", PDU, "L1-DH-101", (2.6, 2.9), "PO-30121", 1, "A-1420"),
    ("PDU-2A", PDU, "L1-DH-102", (1.9, 5.9), "PO-30121", 1, "A-1520"),
    ("PDU-2B", PDU, "L1-DH-102", (2.6, 5.9), "PO-30121", 1, "A-1520"),
    ("UPS-2A", UPS, "L2-UPS-201", (1.0, 2.5), "PO-30123", 1, "A-1610"),
    ("UPS-2B", UPS, "L2-UPS-202", (3.0, 2.5), "PO-30123", 1, "A-1620"),
    ("BATT-2A", BATT, "L2-BATT-203", (1.0, 5.0), "PO-30123", 2, "A-1630"),
    ("BATT-2B", BATT, "L2-BATT-204", (3.0, 5.0), "PO-30123", 2, "A-1631"),
    ("BUS-1A", BUS, "L1-DH-101", None, "PO-30125", 1, "A-1430"),
    ("BUS-1B", BUS, "L1-DH-102", None, "PO-30125", 1, "A-1530"),
    ("P-CHW-1", PUMP_CHW, "L3-MECH-301", (0.6, 2.2), "PO-30127", 1, "A-1710"),
    ("P-CHW-2", PUMP_CHW, "L3-MECH-301", (1.2, 2.2), "PO-30127", 1, "A-1710"),
    ("P-CW-1", PUMP_CW, "L3-MECH-301", (0.6, 3.6), "PO-30127", 1, "A-1710"),
    ("P-CW-2", PUMP_CW, "L3-MECH-301", (1.2, 3.6), "PO-30127", 1, "A-1710"),
]
# busway runs drawn as polylines (grid coords)
BUSWAY_PATHS = {
    "BUS-1A": [(0.6, 1.4), (2.3, 1.4), (2.3, 2.5)],
    "BUS-1B": [(0.6, 4.4), (2.3, 4.4), (2.3, 5.5)],
}

SUBMITTALS = {
    # tag: (submittal_id, rev, status, date, overrides-to-attributes or None)
    "CH-4A": ("SUB-236416-001", 1, "approved", "2026-11-20"),
    "CH-4B": ("SUB-236416-002", 1, "approved", "2026-11-20"),
    "CH-4C": ("SUB-236416-003", 0, "pending", "2027-02-22"),
    "GEN-01": ("SUB-263213-001", 0, "approved", "2026-10-30"),
    "GEN-02": ("SUB-263213-002", 0, "approved", "2026-10-30"),
    "GEN-03": ("SUB-263213-003", 0, "approved", "2026-10-30"),
    "SWGR-MV-1": ("SUB-261300-001", 1, "approved", "2026-09-18"),
    "TX-1": ("SUB-261200-001", 0, "approved", "2026-08-14"),
    "TX-2": ("SUB-261200-002", 0, "approved", "2026-08-14"),
    "SWBD-1A": ("SUB-262413-001", 1, "approved", "2026-12-04"),
    "SWBD-1B": ("SUB-262413-002", 1, "revise_resubmit", "2027-02-19"),
    "ATS-1": ("SUB-263600-001", 0, "approved_as_noted", "2026-12-11"),
    "ATS-2": ("SUB-263600-002", 0, "approved_as_noted", "2026-12-11"),
    "CRAH-101-01": ("SUB-238123-001", 0, "approved", "2026-12-18"),
    "CRAH-101-02": ("SUB-238123-002", 0, "approved", "2026-12-18"),
    "CRAH-101-03": ("SUB-238123-003", 0, "approved", "2026-12-18"),
    "CRAH-102-01": ("SUB-238123-004", 0, "approved", "2026-12-18"),
    "CRAH-102-02": ("SUB-238123-005", 0, "approved", "2026-12-18"),
    "CRAH-102-03": ("SUB-238123-006", 0, "approved", "2026-12-18"),
    "PDU-1A": ("SUB-262600-001", 0, "approved", "2027-01-08"),
    "PDU-1B": ("SUB-262600-002", 0, "approved", "2027-01-08"),
    "PDU-2A": ("SUB-262600-003", 0, "approved", "2027-01-08"),
    "PDU-2B": ("SUB-262600-004", 0, "approved", "2027-01-08"),
    "UPS-2A": ("SUB-263353-001", 0, "approved", "2026-11-06"),
    "UPS-2B": ("SUB-263353-002", 0, "approved", "2026-11-06"),
    "BATT-2A": ("SUB-263353-003", 0, "pending", "2027-02-25"),
    "BATT-2B": ("SUB-263353-004", 0, "pending", "2027-02-25"),
    "BUS-1A": ("SUB-262500-001", 0, "approved_as_noted", "2027-01-15"),
    "BUS-1B": ("SUB-262500-002", 0, "approved_as_noted", "2027-01-15"),
    "P-CHW-1": ("SUB-232123-001", 0, "approved", "2026-10-09"),
    "P-CHW-2": ("SUB-232123-002", 0, "approved", "2026-10-09"),
    "P-CW-1": ("SUB-232123-003", 0, "approved", "2026-10-09"),
    "P-CW-2": ("SUB-232123-004", 0, "approved", "2026-10-09"),
}
SUBMITTAL_NOTES = {
    "SWBD-1B": {"review_comment": "Submitted bus bracing 65 kAIC; specification requires 100 kAIC. Revise and resubmit."},
    "ATS-1": {"review_comment": "Provide 3-cycle closing rating per note 4."},
    "ATS-2": {"review_comment": "Provide 3-cycle closing rating per note 4."},
    "BUS-1A": {"review_comment": "Confirm plug-in unit spacing at row ends."},
    "BUS-1B": {"review_comment": "Confirm plug-in unit spacing at row ends."},
}

PO_LINES = [
    # po, line, vendor, description, manufacturer, model, qty, uom, tags, required_on_site, status
    ("PO-30111", 1, "Trane U.S. Inc.", "Water-cooled centrifugal chiller, 1000 tons, 4160V", "Trane", "CenTraVac CVHF", 3, "ea", ["CH-4A", "CH-4B", "CH-4C"], "2027-03-15", "partially_delivered"),
    ("PO-30111", 2, "Trane U.S. Inc.", "Factory start-up and commissioning, chillers", "Trane", "", 1, "lot", [], "2027-04-20", "open"),
    ("PO-30112", 1, "Caterpillar Inc.", "Diesel generator set 2500 ekW standby, 480V, sound-attenuated enclosure", "Caterpillar", "3516C", 3, "ea", ["GEN-01", "GEN-02", "GEN-03"], "2027-03-06", "partially_delivered"),
    ("PO-30112", 2, "Caterpillar Inc.", "Load bank testing, 4 hours per unit", "Caterpillar", "", 3, "ea", [], "2027-04-10", "open"),
    ("PO-30113", 1, "ABB Inc.", "15 kV arc-resistant metal-clad switchgear lineup, 2000A main bus", "ABB", "SafeGear", 1, "lineup", ["SWGR-MV-1"], "2027-02-20", "delivered"),
    ("PO-30114", 1, "Eaton Corporation", "Three-phase pad-mounted transformer 3000 kVA, 13.8kV - 480Y/277V", "Eaton", "Cooper Power series three-phase pad-mounted transformer", 2, "ea", ["TX-1", "TX-2"], "2027-02-20", "delivered"),
    ("PO-30117", 1, "Eaton Corporation", "LV distribution switchboard 4000A, 480Y/277V, 100 kAIC", "Eaton", "Pow-R-Line Xpert", 2, "ea", ["SWBD-1A", "SWBD-1B"], "2027-03-01", "open"),
    ("PO-30118", 1, "ASCO Power Technologies", "Bypass-isolation automatic transfer switch 3000A 4-pole 480V", "ASCO", "7000 Series bypass-isolation transfer switch", 2, "ea", ["ATS-1", "ATS-2"], "2027-02-26", "delivered"),
    ("PO-30119", 1, "Vertiv Corporation", "Chilled-water CRAH, 115 kW net sensible, downflow, EC fans", "Vertiv", "Liebert CW CW114", 6, "ea", ["CRAH-101-01", "CRAH-101-02", "CRAH-101-03", "CRAH-102-01", "CRAH-102-02", "CRAH-102-03"], "2027-03-02", "open"),
    ("PO-30121", 1, "Vertiv Corporation", "Power distribution unit 500 kVA, 480V in, 208/120V out (ships in 2 releases)", "Vertiv", "Liebert PPC", 4, "ea", ["PDU-1A", "PDU-1B", "PDU-2A", "PDU-2B"], "2027-03-08", "open"),
    ("PO-30123", 1, "Schneider Electric", "UPS 1250 kW, 480V, modular", "Schneider Electric", "Galaxy VX", 2, "ea", ["UPS-2A", "UPS-2B"], "2027-02-26", "delivered"),
    ("PO-30123", 2, "Schneider Electric", "Lithium-ion battery cabinet, 17 x 2.04 kWh modules", "Schneider Electric", "Galaxy Lithium-ion Battery Cabinet UL (LIBSESMG17UL)", 2, "ea", ["BATT-2A", "BATT-2B"], "2027-03-15", "open"),
    ("PO-30125", 1, "Eaton Corporation", "Feeder busway 2000A Cu, 10 ft straight section", "Eaton", "Pow-R-Way III", 24, "ea", ["BUS-1A", "BUS-1B"], "2027-03-04", "open"),
    ("PO-30125", 2, "Eaton Corporation", "Busway flanged end, switchboard connection", "Eaton", "Pow-R-Way III", 2, "ea", ["BUS-1A", "BUS-1B"], "2027-03-04", "open"),
    ("PO-30127", 1, "Xylem Inc. (Bell & Gossett)", "End-suction pump 1500 gpm, chilled / condenser water", "Bell & Gossett", "Series e-1510", 4, "ea", ["P-CHW-1", "P-CHW-2", "P-CW-1", "P-CW-2"], "2027-02-18", "delivered"),
]

SCHEDULE = [
    # id, name, room, start, finish, preds, status
    ("A-1000", "Generator pads 1-2 pour and cure", "SITE-YARD-GEN", "2027-02-01", "2027-02-12", [], "complete"),
    ("A-1010", "Generator pad 3 pour and cure", "SITE-YARD-GEN", "2027-02-26", "2027-03-08", [], "in_progress"),
    ("A-1020", "Set GEN-01 and GEN-02 on pads", "SITE-YARD-GEN", "2027-02-22", "2027-03-02", ["A-1000"], "in_progress"),
    ("A-1030", "Set GEN-03 on pad 3", "SITE-YARD-GEN", "2027-03-09", "2027-03-11", ["A-1010"], "not_started"),
    ("A-1100", "Transformer pads TX-1 / TX-2", "SITE-YARD-TX", "2027-02-01", "2027-02-10", [], "complete"),
    ("A-1110", "Set TX-1 on pad", "SITE-YARD-TX", "2027-02-24", "2027-02-26", ["A-1100"], "complete"),
    ("A-1120", "Set TX-2 on pad", "SITE-YARD-TX", "2027-03-04", "2027-03-06", ["A-1100"], "in_progress"),
    ("A-1200", "MV switchgear room 110 ready (walls, epoxy, housekeeping pads)", "L1-ELEC-110", "2027-02-01", "2027-02-17", [], "complete"),
    ("A-1210", "Set MV switchgear SWGR-MV-1", "L1-ELEC-110", "2027-03-01", "2027-03-04", ["A-1200"], "in_progress"),
    ("A-1300", "Main electrical room 111 ready", "L1-ELEC-111", "2027-02-01", "2027-02-19", [], "complete"),
    ("A-1310", "Set LV switchboards SWBD-1A / SWBD-1B", "L1-ELEC-111", "2027-03-02", "2027-03-06", ["A-1300"], "in_progress"),
    ("A-1320", "Set transfer switches ATS-1 / ATS-2", "L1-ELEC-111", "2027-02-26", "2027-03-03", ["A-1300"], "in_progress"),
    ("A-1400", "Data Hall 101 raised floor and ceiling grid", "L1-DH-101", "2027-01-18", "2027-02-19", [], "complete"),
    ("A-1410", "Set CRAH units Data Hall 101", "L1-DH-101", "2027-03-02", "2027-03-05", ["A-1400"], "in_progress"),
    ("A-1420", "Set PDUs Data Hall 101", "L1-DH-101", "2027-03-02", "2027-03-05", ["A-1400"], "in_progress"),
    ("A-1430", "Install busway BUS-1A, Data Hall 101", "L1-DH-101", "2027-03-08", "2027-03-12", ["A-1400", "A-1420"], "not_started"),
    ("A-1500", "Data Hall 102 raised floor and ceiling grid", "L1-DH-102", "2027-01-25", "2027-02-26", [], "complete"),
    ("A-1510", "Set CRAH units Data Hall 102", "L1-DH-102", "2027-03-03", "2027-03-09", ["A-1500"], "in_progress"),
    ("A-1520", "Set PDUs Data Hall 102", "L1-DH-102", "2027-03-08", "2027-03-10", ["A-1500"], "not_started"),
    ("A-1530", "Install busway BUS-1B, Data Hall 102", "L1-DH-102", "2027-03-11", "2027-03-16", ["A-1500", "A-1520"], "not_started"),
    ("A-1600", "UPS Room A 201 ready", "L2-UPS-201", "2027-01-25", "2027-02-12", [], "complete"),
    ("A-1601", "UPS Room B 202 ready", "L2-UPS-202", "2027-01-25", "2027-02-12", [], "complete"),
    ("A-1602", "Battery rooms 203 / 204 ready (ventilation, fire suppression)", "L2-BATT-203", "2027-02-15", "2027-03-12", [], "in_progress"),
    ("A-1610", "Set UPS-2A", "L2-UPS-201", "2027-03-01", "2027-03-03", ["A-1600"], "in_progress"),
    ("A-1620", "Set UPS-2B", "L2-UPS-202", "2027-03-08", "2027-03-10", ["A-1601"], "not_started"),
    ("A-1630", "Set battery cabinet BATT-2A", "L2-BATT-203", "2027-03-15", "2027-03-17", ["A-1602"], "not_started"),
    ("A-1631", "Set battery cabinet BATT-2B", "L2-BATT-204", "2027-03-15", "2027-03-17", ["A-1602"], "not_started"),
    ("A-1700", "Pump room 301 ready (pads, drains)", "L3-MECH-301", "2027-01-11", "2027-02-05", [], "complete"),
    ("A-1710", "Set chilled / condenser water pumps", "L3-MECH-301", "2027-03-01", "2027-03-09", ["A-1700"], "in_progress"),
    ("A-1800", "Chiller plant 401 slab and dunnage steel", "L4-MECH-401", "2027-01-11", "2027-02-26", [], "complete"),
    ("A-1801", "Chiller plant 402 dunnage steel release (structural RFI-0147 open)", "L4-MECH-402", "2027-02-15", "2027-03-19", [], "in_progress"),
    ("A-1810", "Rig and set CH-4A", "L4-MECH-401", "2027-03-08", "2027-03-10", ["A-1800"], "not_started"),
    ("A-1820", "Rig and set CH-4B and CH-4C", "L4-MECH-402", "2027-03-22", "2027-03-26", ["A-1801"], "not_started"),
]

DELIVERIES = [
    ("DEL-0401", "PO-30111", "2027-02-15", "WH-BAY-01", "received"),
    ("DEL-0402", "PO-30112", "2027-02-22", "SITE-GATE-1", "received"),
    ("DEL-0403", "PO-30112", "2027-03-06", "SITE-GATE-1", "expected"),
    ("DEL-0404", "PO-30113", "2027-02-19", "SITE-GATE-1", "received"),
    ("DEL-0405", "PO-30114", "2027-02-20", "SITE-GATE-1", "received"),
    ("DEL-0406", "PO-30117", "2027-03-01", "SITE-GATE-1", "expected"),
    ("DEL-0407", "PO-30118", "2027-02-25", "SITE-GATE-1", "received"),
    ("DEL-0408", "PO-30119", "2027-03-02", "SITE-GATE-1", "expected"),
    ("DEL-0409", "PO-30121", "2027-03-02", "SITE-GATE-1", "expected"),
    ("DEL-0410", "PO-30121", "2027-03-08", "SITE-GATE-1", "expected"),
    ("DEL-0411", "PO-30123", "2027-02-24", "SITE-GATE-1", "received"),
    ("DEL-0412", "PO-30123", "2027-02-26", "SITE-GATE-1", "received"),
    ("DEL-0413", "PO-30123", "2027-03-15", "SITE-GATE-1", "expected"),
    ("DEL-0414", "PO-30125", "2027-03-04", "SITE-GATE-1", "expected"),
    ("DEL-0415", "PO-30127", "2027-02-18", "SITE-GATE-1", "received"),
]

REFERENCE_LEAD_TIMES = [
    # equipment_class, metric, low, high, unit, as_of, source_url, note
    ("transformer (all classes surveyed)", "average lead time", 120, 120, "weeks", "2024",
     "https://www.woodmac.com/news/opinion/supply-shortages-and-an-inflexible-market-give-rise-to-high-power-transformer-lead-times/",
     "Wood Mackenzie (B. Boucher, 2 Apr 2024): up from about 50 weeks in 2021"),
    ("large power transformer (substation / GSU)", "lead time range", 80, 210, "weeks", "2024",
     "https://www.woodmac.com/news/opinion/supply-shortages-and-an-inflexible-market-give-rise-to-high-power-transformer-lead-times/",
     "Wood Mackenzie (B. Boucher, 2 Apr 2024)"),
]

# ------------------------------------------------------------------ captures
# Each capture: id, local time, kind, file, device, hint(room|None), hint_source, note,
# plus 'make' (how render_media builds the file) and 'truth'.
# truth.findings: list of (code, subject_tag|None, location_room_id|None, notes)
# truth.links: list of (mention, entity_tag|None)
ROLES = {
    "superintendent": {"voice": "Daniel", "rate": 178},
    "mep_coordinator": {"voice": "Samantha", "rate": 182},
    "electrical_foreman": {"voice": "Rishi", "rate": 172},
    "mechanical_foreman": {"voice": "Karen", "rate": 176},
    "warehouse_lead": {"voice": "Moira", "rate": 170},
    "project_engineer": {"voice": "Tessa", "rate": 180},
}

C = []


def cap(cid, t, kind, file, device, hint, src, note, make, findings=(), links=()):
    C.append({
        "capture_id": cid, "sim_time": f"2027-03-{t}{TZ}", "kind": kind, "file": file, "device_id": device,
        "location_hint": hint, "hint_source": src if hint else None, "note": note,
        "make": make, "findings": list(findings), "links": list(links),
    })


# ---- Day 1, Mon 1 Mar: warehouse, first deliveries
cap("cap_001", "01T08:10:00", "photo", "captures/day01/IMG_4102.jpg", "dev-phone-wh01", "WH-BAY-02", "qr_door_tag",
    "bay 2 walk", {"bg": "warehouse", "crop": (0.0, 0.05, 0.75, 0.95),
                   "labels": [{"kind": "crate", "lines": ["TRANE", "CenTraVac CVHF", "TAG: CH-4B", "PO 30111 / LN 1", "SHIP TO: PROJECT ALPHA"], "at": (0.17, 0.60), "w": 0.20, "rot": -3}],
                   "signs": [{"text": "WH-BAY-02", "sub": "BAY 02", "at": (0.12, 0.12), "w": 0.18}]},
    links=[("CH-4B", "CH-4B")])
cap("cap_002", "01T08:40:00", "voice", "captures/day01/VN_0301_0840.wav", "dev-phone-wh01", None, None, None,
    {"speaker": "warehouse_lead", "text": "Warehouse update, Monday morning. Bay two has both Trane CenTraVac crates, C H four A and C H four B, strapped down on cribbing. The third chiller, four C, is still at the factory, no ship date yet. Nothing else moved out of bay two today."},
    links=[("C H four A", "CH-4A"), ("C H four B", "CH-4B"), ("four C", "CH-4C")])
cap("cap_003", "01T10:15:00", "slip", "captures/day01/IMG_4110.jpg", "dev-tablet-gate1", "SITE-GATE-1", "qr_door_tag",
    "Eaton swbd delivery", {"doc": "packing_list", "vendor": "Eaton Corporation", "doc_no": "PL-7736104", "po": "PO-30117",
                            "date": "03/01/2027", "carrier": "Estes Express Lines", "lines": [
                                ("1", "Pow-R-Line Xpert switchboard 4000A 480Y/277V  TAG SWBD-1A", "1", "1"),
                                ("2", "Pow-R-Line Xpert switchboard 4000A 480Y/277V  TAG SWBD-1B", "1", "1")],
                            "received_note": "rec'd 2 of 2, no damage  -gate"},
    links=[("SWBD-1A", "SWBD-1A"), ("SWBD-1B", "SWBD-1B")])
cap("cap_004", "01T13:30:00", "nameplate", "captures/day01/IMG_4121.jpg", "dev-phone-07", "SITE-YARD-GEN", "ble_beacon",
    None, {"bg": "gen_cat", "crop": (0.30, 0.10, 0.95, 0.95), "nameplate": {"tag": "GEN-01", "mfr": "CATERPILLAR", "lines": [
        "MODEL 3516C   GEN SET", "SERIAL  LKB01274", "2500 ekW STANDBY  /  2250 ekW PRIME", "480Y/277 V  3 PH  60 Hz  1800 RPM"],
        "at": (0.42, 0.55), "w": 0.36}},
    findings=[("VERIFIED_MATCH", "GEN-01", "SITE-YARD-GEN", "GEN-01 on its pad, nameplate matches approved submittal")],
    links=[("GEN-01", "GEN-01")])

# ---- Day 2, Tue 2 Mar: CRAH delivery short + damaged, PDU partial, unmatched crate, Tuesday decision
cap("cap_005", "02T07:45:00", "slip", "captures/day02/IMG_4133.jpg", "dev-tablet-gate1", "SITE-GATE-1", "qr_door_tag",
    None, {"doc": "bol", "vendor": "Vertiv Corporation", "doc_no": "BOL 0088412976", "po": "PO-30119", "date": "03/02/2027",
           "carrier": "Old Dominion Freight Line", "lines": [
               ("1", "Liebert CW CW114 chilled water unit, downflow, crated", "6", "6")],
           "received_note": "RECEIVED 5 - ONE SHORT, 5 crates on truck", "glare": True},
    findings=[("SHORT_SHIPMENT", None, "SITE-GATE-1", "PO-30119 line 1: 6 ordered and 6 listed on BOL, receiver counted 5; single shipment planned (DEL-0408). Units are identical so the missing tag is unknown -> subject null, PO line PO-30119#1")],
    )
cap("cap_006", "02T08:05:00", "photo", "captures/day02/IMG_4135.jpg", "dev-phone-07", "L1-DOCK-120", "qr_door_tag",
    "dented unit on dock", {"bg": "ahu_beem", "crop": (0.05, 0.05, 0.85, 0.95), "dent": (0.30, 0.55, 0.16),
                            "nameplate": {"tag": "CRAH-102-02", "mfr": "VERTIV / LIEBERT", "lines": ["MODEL CW114  DOWNFLOW", "S/N 2412-CW-60417", "460V 3PH 60HZ  FLA 31.0"], "at": (0.66, 0.40), "w": 0.26},
                            "tags": [{"text": ["DAMAGED", "HOLD - DO NOT SET", "OS&D 0412"], "at": (0.44, 0.62), "w": 0.13}],
                            "signs": [{"text": "L1-DOCK-120", "sub": "LOADING DOCK", "at": (0.72, 0.12), "w": 0.17}]},
    findings=[("DAMAGED_ON_ARRIVAL", "CRAH-102-02", "L1-DOCK-120", "crushed side panel + red OS&D hold tag on CRAH-102-02")],
    links=[("CRAH-102-02", "CRAH-102-02")])
cap("cap_007", "02T09:30:00", "voice", "captures/day02/VN_0302_0930.wav", "dev-phone-01", None, None, None,
    {"speaker": "superintendent", "text": "Quick one for the record, Tuesday. The feeder busway in hall one oh two isn't hung yet, so the second PDU, P D U two B, we'll land it in data hall one oh one for now, over by column C four. Temporary. We'll shift it back when the busway's in."},
    links=[("P D U two B", "PDU-2B"), ("the second PDU", "PDU-2B")])
cap("cap_008", "02T11:00:00", "slip", "captures/day02/IMG_4141.jpg", "dev-tablet-gate1", None, None, None,
    {"doc": "packing_list", "vendor": "Vertiv Corporation", "doc_no": "PL 51-0093317", "po": "PO-30121", "date": "03/02/2027",
     "carrier": "XPO", "banner": "PARTIAL SHIPMENT 1 OF 2 - BALANCE TO SHIP 03/08/2027 PER RELEASE SCHEDULE", "lines": [
         ("1", "Liebert PPC 500 kVA PDU  TAG PDU-1A", "1", "1"),
         ("1", "Liebert PPC 500 kVA PDU  TAG PDU-1B", "1", "1")],
     "received_note": "2 units ok"},
    links=[("PDU-1A", "PDU-1A"), ("PDU-1B", "PDU-1B")])
cap("cap_009", "02T14:20:00", "photo", "captures/day02/IMG_4150.jpg", "dev-phone-07", None, None, "crate nobody claimed",
    {"bg": "laydown", "crop": (0.05, 0.10, 0.90, 0.85),
     "labels": [{"kind": "crate", "lines": ["ABB", "ACH580 DRIVE", "TAG: VFD-CT-3", "PO 30188", "SHIP TO: SITE"], "at": (0.30, 0.40), "w": 0.20, "rot": 2}],
     "signs": [{"text": "LAYDOWN A", "sub": "SITE-LAYDOWN-A", "at": (0.78, 0.18), "w": 0.18}]},
    findings=[("UNMATCHED_ITEM", None, "SITE-LAYDOWN-A", "ABB ACH580 drive tagged VFD-CT-3 on PO 30188: no such tag or PO in the project")],
    links=[("VFD-CT-3", None), ("PO 30188", None)])

# ---- Day 3, Wed 3 Mar: installs verified, ambiguous CRAH voice note
cap("cap_010", "03T08:30:00", "photo", "captures/day03/IMG_4166.jpg", "dev-phone-03", "L2-UPS-201", "qr_door_tag", None,
    {"bg": "ups_mge", "crop": (0.0, 0.0, 1.0, 1.0),
     "nameplate": {"tag": "UPS-2A", "mfr": "SCHNEIDER ELECTRIC", "lines": ["GALAXY VX  1250 kW", "480 V 3PH 60 Hz", "S/N QD2311250078"], "at": (0.30, 0.30), "w": 0.24}},
    findings=[("VERIFIED_MATCH", "UPS-2A", "L2-UPS-201", "UPS-2A set in UPS Room A as drawn")],
    links=[("UPS-2A", "UPS-2A")])
cap("cap_011", "03T10:00:00", "photo", "captures/day03/IMG_4171.jpg", "dev-phone-03", None, None, None,
    {"bg": "swgr", "crop": (0.0, 0.0, 1.0, 1.0),
     "labels": [{"kind": "label", "lines": ["SWGR-MV-1", "15kV  2000A  ABB SAFEGEAR"], "at": (0.18, 0.18), "w": 0.20, "rot": 0}],
     "signs": [{"text": "L1-ELEC-110", "sub": "MV SWITCHGEAR", "at": (0.78, 0.30), "w": 0.15}]},
    findings=[("VERIFIED_MATCH", "SWGR-MV-1", "L1-ELEC-110", "location from door sign only (no hint)")],
    links=[("SWGR-MV-1", "SWGR-MV-1")])
cap("cap_012", "03T13:15:00", "nameplate", "captures/day03/IMG_4178.jpg", "dev-phone-03", "L1-ELEC-111", "ble_beacon", None,
    {"bg": "ats", "crop": (0.35, 0.30, 1.0, 1.0),
     "nameplate": {"tag": "ATS-1", "mfr": "ASCO", "lines": ["7000 SERIES BYPASS-ISOLATION", "3000 A  4 POLE  480 V", "SERIAL 1187734-002"], "at": (0.30, 0.25), "w": 0.30}},
    findings=[("VERIFIED_MATCH", "ATS-1", "L1-ELEC-111", "submittal approved_as_noted counts as approved: no INSTALL_BEFORE_APPROVAL")],
    links=[("ATS-1", "ATS-1")])
cap("cap_013", "03T15:40:00", "voice", "captures/day03/VN_0303_1540.wav", "dev-phone-05", None, None, None,
    {"speaker": "mechanical_foreman", "text": "Heads up. One of the Liebert units in data hall one oh one is weeping at the condensate pan, there's water on the tiles. I didn't grab the tag, I was on my way out. Somebody check it before they close the floor tomorrow."},
    findings=[("AMBIGUOUS_IDENTITY", None, "L1-DH-101", "three identical Liebert CW units in L1-DH-101 (CRAH-101-01/02/03); no tag spoken -> ask which one")])

# ---- Day 4, Thu 4 Mar: stale record, CH-4B moves to laydown, coordination walk, over shipment
cap("cap_014", "04T07:30:00", "photo", "captures/day04/IMG_4190.jpg", "dev-phone-wh01", "WH-BAY-03", "qr_door_tag", None,
    {"bg": "warehouse", "crop": (0.25, 0.0, 1.0, 0.9),
     "labels": [{"kind": "crate", "lines": ["SCHNEIDER ELECTRIC", "GALAXY VX UPS 1250kW", "TAG: UPS-2B", "PO 30123 LN 1", "HANDLE WITH CARE"], "at": (0.74, 0.62), "w": 0.24, "rot": 2}],
     "signs": [{"text": "WH-BAY-03", "sub": "BAY 03", "at": (0.85, 0.10), "w": 0.16}]},
    findings=[("STALE_RECORD", "UPS-2B", "WH-BAY-03", "DEL-0412 'received' 2027-02-26 and PO-30123#1 'delivered', but UPS-2B is still crated in the off-site warehouse")],
    links=[("UPS-2B", "UPS-2B")])
cap("cap_015", "04T09:00:00", "photo", "captures/day04/IMG_4196.jpg", "dev-phone-07", "SITE-LAYDOWN-A", "ble_beacon", None,
    {"bg": "laydown2", "crop": (0.10, 0.15, 0.85, 0.95),
     "labels": [{"kind": "crate", "lines": ["TRANE", "CenTraVac CVHF", "TAG: CH-4B", "PO 30111 / LN 1"], "at": (0.45, 0.60), "w": 0.20, "rot": -2}]},
    links=[("CH-4B", "CH-4B")])
cap("cap_016", "04T10:00:00", "meeting", "captures/day04/MEET_0304_1000.wav", "dev-phone-01", None, None,
    "Thursday coordination walk, L3/L4 + data halls", {"script": "meeting"},
    links=[("the big Trane unit", "CH-4B"), ("four B", "CH-4B"), ("the second PDU by the column", "PDU-2B"),
           ("two B", "PDU-2B"), ("the dented CRAH", "CRAH-102-02"), ("one oh two dash oh two", "CRAH-102-02")])
cap("cap_017", "04T14:00:00", "slip", "captures/day04/IMG_4211.jpg", "dev-tablet-gate1", "SITE-GATE-1", "qr_door_tag", None,
    {"doc": "packing_list", "vendor": "Eaton Corporation", "doc_no": "PL-7736988", "po": "PO-30125", "date": "03/04/2027",
     "carrier": "Estes Express Lines", "lines": [
         ("1", "Pow-R-Way III feeder busway 2000A Cu 10FT straight", "24", "26"),
         ("2", "Pow-R-Way III flanged end, switchboard connection", "2", "2")],
     "received_note": "counted 26 straight lengths"},
    findings=[("OVER_SHIPMENT", None, "SITE-GATE-1", "PO-30125 line 1: 24 ordered, 26 shipped and counted (bulk busway lengths for BUS-1A/BUS-1B -> subject null). Line 2 matches.")],
    )

# ---- Day 5, Fri 5 Mar: conflicting decision, TX-1 stale, install before approval
cap("cap_018", "05T07:20:00", "voice", "captures/day05/VN_0305_0720.wav", "dev-phone-05", None, None, None,
    {"speaker": "mechanical_foreman", "text": "Morning, Friday. On the dinged Liebert, one oh two dash oh two. We're keeping it. Vertiv's sending a new side panel, we swap it on site, and we set it in hall one oh two on Monday. Not shipping it back, that's six weeks we don't have."},
    findings=[("CONFLICTING_DECISIONS", "CRAH-102-02", "L1-DH-102", "contradicts the 3/4 walk decision (MEP coordinator: return CRAH-102-02 to Vertiv, do not set). Different role, no explicit override -> needs human")],
    links=[("one oh two dash oh two", "CRAH-102-02"), ("the dinged Liebert", "CRAH-102-02")])
cap("cap_019", "05T09:40:00", "photo", "captures/day05/IMG_4230.jpg", "dev-phone-07", None, None, None,
    {"bg": "tx_vermont", "crop": (0.0, 0.0, 1.0, 1.0), "cover": [(0.54, 0.34, 0.72, 0.70), (0.82, 0.22, 0.97, 0.54)],
     "nameplate": {"tag": "TX-1", "mfr": "EATON", "lines": ["COOPER POWER SERIES 3PH PAD-MOUNT", "3000 kVA   65C RISE", "HV 13800 DELTA  LV 480Y/277", "IMP 5.75%   FR3 FLUID"], "at": (0.36, 0.52), "w": 0.24},
     "signs": [{"text": "LAYDOWN A", "sub": "SITE-LAYDOWN-A", "at": (0.12, 0.10), "w": 0.17}]},
    findings=[("STALE_RECORD", "TX-1", "SITE-LAYDOWN-A", "schedule A-1110 'Set TX-1 on pad' is complete (finish 2027-02-26) but TX-1 sits on cribbing in Laydown A")],
    links=[("TX-1", "TX-1")])
cap("cap_020", "05T11:00:00", "photo", "captures/day05/IMG_4236.jpg", "dev-phone-03", "L1-ELEC-111", "qr_door_tag", None,
    {"bg": "ats", "crop": (0.0, 0.25, 0.55, 1.0),
     "labels": [{"kind": "label", "lines": ["SWBD-1B", "4000A 480Y/277V", "EATON POW-R-LINE XPERT"], "at": (0.45, 0.20), "w": 0.30, "rot": 0}]},
    findings=[("INSTALL_BEFORE_APPROVAL", "SWBD-1B", "L1-ELEC-111", "SUB-262413-002 is revise_resubmit (65 vs 100 kAIC) but SWBD-1B is set")],
    links=[("SWBD-1B", "SWBD-1B")])
cap("cap_021", "05T13:30:00", "nameplate", "captures/day05/IMG_4240.jpg", "dev-phone-03", "L1-ELEC-111", "qr_door_tag", None,
    {"bg": "swgr", "crop": (0.0, 0.10, 0.60, 0.90),
     "nameplate": {"tag": "SWBD-1A", "mfr": "EATON", "lines": ["POW-R-LINE XPERT SWITCHBOARD", "4000 A  480Y/277 V  3PH 4W", "SCCR 100 kA"], "at": (0.40, 0.35), "w": 0.30}},
    findings=[("VERIFIED_MATCH", "SWBD-1A", "L1-ELEC-111", "approved submittal, correct room")],
    links=[("SWBD-1A", "SWBD-1A")])

# ---- Day 6, Sat 6 Mar: GEN-03 arrives early to an unready pad, TX-2 nameplate mismatch
cap("cap_022", "06T07:50:00", "slip", "captures/day06/IMG_4252.jpg", "dev-tablet-gate1", "SITE-GATE-1", "qr_door_tag", None,
    {"doc": "delivery_ticket", "vendor": "Caterpillar Inc.", "doc_no": "DT 3516-77810", "po": "PO-30112", "date": "03/06/2027",
     "carrier": "Lowboy - Landstar", "lines": [("1", "3516C diesel generator set 2500 ekW  TAG GEN-03", "1", "1")],
     "received_note": "set direct to yard per crane plan"},
    links=[("GEN-03", "GEN-03")])
cap("cap_023", "06T10:30:00", "photo", "captures/day06/IMG_4258.jpg", "dev-phone-07", "SITE-YARD-GEN", "ble_beacon", None,
    {"bg": "gen_bank", "crop": (0.0, 0.05, 1.0, 1.0),
     "labels": [{"kind": "label", "lines": ["GEN-03", "CAT 3516C 2500 ekW"], "at": (0.55, 0.40), "w": 0.14, "rot": 0}],
     "signs": [{"text": "PAD 3 - CURING", "sub": "NO LOADS UNTIL 03/08", "at": (0.30, 0.78), "w": 0.18}]},
    findings=[("AREA_NOT_READY", "GEN-03", "SITE-YARD-GEN", "GEN-03 set while predecessor A-1010 'Generator pad 3 pour and cure' is in_progress (finish 03-08)")],
    links=[("GEN-03", "GEN-03")])
cap("cap_024", "06T13:00:00", "nameplate", "captures/day06/IMG_4263.jpg", "dev-phone-07", "SITE-YARD-TX", "ble_beacon", None,
    {"bg": "tx_baltimore", "crop": (0.10, 0.35, 0.95, 0.95),
     "nameplate": {"tag": "TX-2", "mfr": "EATON", "lines": ["COOPER POWER SERIES 3PH PAD-MOUNT", "2500 kVA   65C RISE", "HV 13800 DELTA  LV 480Y/277", "IMP 5.75%   FR3 FLUID"], "at": (0.50, 0.45), "w": 0.30}},
    findings=[("SPEC_MISMATCH", "TX-2", "SITE-YARD-TX", "nameplate 2500 kVA vs approved submittal SUB-261200-002 / PO-30114 3000 kVA")],
    links=[("TX-2", "TX-2")])

# ---- Day 7, Sun 7 Mar: CH-4B where the walk put it, pump with a lying beacon
cap("cap_025", "07T09:00:00", "nameplate", "captures/day07/IMG_4280.jpg", "dev-phone-03", "L3-MECH-302", "qr_door_tag", None,
    {"bg": "chillers_rochester", "crop": (0.15, 0.20, 0.85, 0.90), "glare_on_tag": True,
     "nameplate": {"tag": "CH-4B", "mfr": "TRANE", "lines": ["CENTRAVAC  CVHF", "1000 TONS  R-514A", "4160 V 3 PH 60 HZ", "S/N L27C01452"], "at": (0.45, 0.45), "w": 0.30}},
    findings=[("DECISION_NOT_IN_SYSTEM", "CH-4B", "L3-MECH-302", "glare makes the tag read 'CH-48' (no such tag; resolves to CH-4B). Planned L4-MECH-402; moved to L3-MECH-302 by the 3/4 walk decision; drawing M-401/M-301, schedule A-1820 and submittal not updated -> RFI/CO")],
    links=[("CH-48", "CH-4B")])
cap("cap_026", "07T11:00:00", "photo", "captures/day07/IMG_4286.jpg", "dev-phone-03", "L3-MECH-302", "ble_beacon", None,
    {"bg": "chiller_bgsu", "crop": (0.0, 0.10, 0.75, 1.0),
     "nameplate": {"tag": "P-CHW-1", "mfr": "BELL & GOSSETT", "lines": ["SERIES e-1510  END SUCTION", "1500 GPM @ 90 FT", "50 HP 460V"], "at": (0.20, 0.55), "w": 0.22},
     "signs": [{"text": "L3-MECH-301", "sub": "PUMP ROOM", "at": (0.70, 0.22), "w": 0.17}]},
    findings=[("VERIFIED_MATCH", "P-CHW-1", "L3-MECH-301", "BLE hint says L3-MECH-302 (beacon bleeding through the shared wall); the door sign in frame reads L3-MECH-301, which is where P-CHW-1 belongs")],
    links=[("P-CHW-1", "P-CHW-1")])

# ---- Day 8, Mon 8 Mar: second PDU release, ambiguous PDU, wrong-room CRAH
cap("cap_027", "08T08:15:00", "slip", "captures/day08/IMG_4301.jpg", "dev-tablet-gate1", None, None, None,
    {"doc": "packing_list", "vendor": "Vertiv Corporation", "doc_no": "PL 51-0093318", "po": "PO-30121", "date": "03/08/2027",
     "carrier": "XPO", "banner": "SHIPMENT 2 OF 2 - ORDER COMPLETE", "lines": [
         ("1", "Liebert PPC 500 kVA PDU  TAG PDU-2A", "1", "1"),
         ("1", "Liebert PPC 500 kVA PDU  TAG PDU-2B", "1", "1")],
     "received_note": "2 units ok, to hall 102"},
    links=[("PDU-2A", "PDU-2A"), ("PDU-2B", "PDU-2B")])
cap("cap_028", "08T10:00:00", "photo", "captures/day08/IMG_4307.jpg", "dev-phone-03", "L1-DH-102", "qr_door_tag", None,
    {"bg": "pdu", "crop": (0.0, 0.0, 1.0, 0.85), "cover": (0.22, 0.00, 0.78, 0.13),
     "labels": [{"kind": "label", "lines": ["PDU-2B", "LIEBERT PPC 500kVA"], "at": (0.50, 0.13), "w": 0.36, "rot": 0, "glare_last": True}]},
    findings=[("AMBIGUOUS_IDENTITY", None, "L1-DH-102", "label glare hides the last character: 'PDU-2?' -> PDU-2A or PDU-2B, both specified in L1-DH-102")])
cap("cap_029", "08T11:30:00", "photo", "captures/day08/IMG_4312.jpg", "dev-phone-03", "L1-DH-102", "qr_door_tag", None,
    {"bg": "ahu_beem", "crop": (0.30, 0.0, 1.0, 1.0),
     "nameplate": {"tag": "CRAH-101-03", "mfr": "VERTIV / LIEBERT", "lines": ["MODEL CW114  DOWNFLOW", "S/N 2412-CW-60409", "460V 3PH 60HZ  FLA 31.0"], "at": (0.35, 0.42), "w": 0.26},
     "signs": [{"text": "L1-DH-102", "sub": "DATA HALL 102", "at": (0.82, 0.12), "w": 0.16}]},
    findings=[("WRONG_LOCATION", "CRAH-101-03", "L1-DH-102", "CRAH-101-03 specified in L1-DH-101; set in Data Hall 102. No decision covers it")],
    links=[("CRAH-101-03", "CRAH-101-03")])

# ---- Day 9, Tue 9 Mar: site-walk video, CH-4A set, lookahead whiteboard
cap("cap_030", "09T09:00:00", "video", "captures/day09/WALK_0309_0900.mp4", "dev-glass-02", None, None,
    "morning site walk", {"script": "video"},
    findings=[("VERIFIED_MATCH", "TX-1", "SITE-YARD-TX", "segment 2: TX-1 now on its pad (resolves the 3/5 stale record)"),
              ("VERIFIED_MATCH", "PDU-2B", "L1-DH-102", "segment 4: clear PDU-2B label in Data Hall 102; Tuesday's move to 101 was reversed on 3/4 -> neither WRONG_LOCATION nor DECISION_NOT_IN_SYSTEM")],
    links=[("GEN-03", "GEN-03"), ("TX-1", "TX-1"), ("switchboard one A", "SWBD-1A"), ("PDU two B", "PDU-2B"), ("CRAH one oh one dash oh three", "CRAH-101-03")])
cap("cap_031", "09T11:00:00", "photo", "captures/day09/IMG_4330.jpg", "dev-phone-03", "L4-MECH-401", "qr_door_tag", None,
    {"bg": "chiller_york", "crop": (0.0, 0.25, 0.78, 1.0),
     "labels": [{"kind": "label", "lines": ["CH-4A", "TRANE CENTRAVAC CVHF 1000T"], "at": (0.50, 0.35), "w": 0.26, "rot": 0}],
     "signs": [{"text": "L4-MECH-401", "sub": "CHILLER PLANT N", "at": (0.12, 0.12), "w": 0.16}]},
    findings=[("VERIFIED_MATCH", "CH-4A", "L4-MECH-401", "CH-4A rigged into 401 as drawn; predecessor A-1800 complete")],
    links=[("CH-4A", "CH-4A")])
cap("cap_032", "09T14:30:00", "whiteboard", "captures/day09/IMG_4338.jpg", "dev-phone-01", None, None, "trailer whiteboard",
    {"board": "lookahead"},
    links=[("CH-4B", "CH-4B"), ("PDU-2B", "PDU-2B"), ("CRAH-102-02", "CRAH-102-02"), ("GEN-03", "GEN-03")])

# ---- Day 10, Wed 10 Mar: UPS-2B finally to site, CH-4B photographed again
cap("cap_033", "10T07:40:00", "whiteboard", "captures/day10/IMG_4351.jpg", "dev-phone-wh01", "WH-BAY-03", "qr_door_tag",
    "transfer note", {"board": "transfer_note"},
    links=[("UPS-2B", "UPS-2B")])
cap("cap_034", "10T13:20:00", "photo", "captures/day10/IMG_4360.jpg", "dev-phone-03", "L2-UPS-202", "qr_door_tag", None,
    {"bg": "ups_mge", "crop": (0.30, 0.0, 1.0, 0.80),
     "nameplate": {"tag": "UPS-2B", "mfr": "SCHNEIDER ELECTRIC", "lines": ["GALAXY VX  1250 kW", "480 V 3PH 60 Hz", "S/N QD2311250081"], "at": (0.35, 0.30), "w": 0.24}},
    findings=[("VERIFIED_MATCH", "UPS-2B", "L2-UPS-202", "UPS-2B set in UPS Room B as drawn")],
    links=[("UPS-2B", "UPS-2B")])
cap("cap_035", "10T15:00:00", "nameplate", "captures/day10/IMG_4366.jpg", "dev-phone-07", "L3-MECH-302", "qr_door_tag", None,
    {"bg": "chillers_rochester", "crop": (0.05, 0.15, 0.80, 0.95),
     "nameplate": {"tag": "CH-4B", "mfr": "TRANE", "lines": ["CENTRAVAC  CVHF", "1000 TONS  R-514A", "4160 V 3 PH 60 HZ", "S/N L27C01452"], "at": (0.50, 0.50), "w": 0.30}},
    links=[("CH-4B", "CH-4B")])

CAPTURES = C
EXTRA_PRODUCTS = [("ABB", "ACH580")]

# ------------------------------------------------------------------ meeting and video scripts
# meeting turns: (role, text). '...' inserts a short pause; fillers are spoken.
MEETING = [
    ("superintendent", "Okay, we're rolling. Thursday walk, it's about ten. Let's, uh, let's start up on four and work down."),
    ("mep_coordinator", "So, um, four oh two. Steel still hasn't released the dunnage. The structural RFI, one forty seven, is still open, and the engineer says maybe two more weeks."),
    ("mechanical_foreman", "Which means the big Trane unit sits in the laydown yard another three weeks. Four B, I mean. It came over from the warehouse this morning, it's on cribbing by the fence."),
    ("superintendent", "Yeah, no. We're not doing that. I'm not leaving a chiller in the mud for three weeks. Three oh two on level three is empty, and the slab's rated for it."),
    ("mep_coordinator", "Piping wise it works. The headers run right past three oh two, we'd add maybe forty feet of pipe. Electrical's the same feeder."),
    ("electrical_foreman", "Yeah, the feeder doesn't care which floor. We just re-pull the last section."),
    ("superintendent", "Okay. Decision. C H four B sets in mechanical three oh two, level three, instead of four oh two. Rig it Sunday. I'll tell the P E to write it up."),
    ("mechanical_foreman", "Copy. Four B to three oh two, Sunday morning. I'll book the rigging crew."),
    ("mep_coordinator", "And four A stays up in four oh one? That room's done."),
    ("superintendent", "Four A stays where it is on the drawing. Four oh one. Nothing changes there. Okay, moving on. Level three, pump room. How are the pumps?"),
    ("mechanical_foreman", "Chilled water pumps are on their pads, condenser pumps are close. Fine. Nothing to decide."),
    ("superintendent", "Good. Data halls. Hang on, let me find it... yeah. Scratch what we said Tuesday about the second PDU by the column."),
    ("electrical_foreman", "The two B? You wanted it in one oh one, by C four."),
    ("superintendent", "Right, forget that. Busway crew says one oh two is hung Monday. So P D U two B stays in data hall one oh two, like the drawing. Nobody moves it."),
    ("electrical_foreman", "Good, less work for us. Two A and two B both in one oh two then, side by side."),
    ("mep_coordinator", "Last one, the dented CRAH from Tuesday. The Liebert, one oh two dash oh two."),
    ("mep_coordinator", "I talked to Vertiv this morning. We send it back on an R M A, do not set it. They ship a replacement unit."),
    ("mechanical_foreman", "Hmm. Okay. That's going to hurt the hall one oh two dates, but, okay."),
    ("superintendent", "Fine by me, it's your call on the mechanical side. Anything else? ... No? Okay, that's it, thanks everybody. Watch the open floor tiles in one oh one."),
]

VIDEO = [
    # (seconds, background key, crop, overlays, role, narration, truth note)
    (16, "gen_dc", (0.0, 0.0, 1.0, 1.0), {}, "superintendent",
     "Tuesday morning walk. Generator yard. GEN one and GEN two are on their pads. GEN three is out on pad three, still behind the barriers.", "GEN-01/02/03 re-observed; no new findings"),
    (17, "tx_2024", (0.0, 0.0, 1.0, 1.0), {"nameplate": {"tag": "TX-1", "mfr": "EATON", "lines": ["COOPER POWER SERIES 3PH PAD-MOUNT", "3000 kVA   65C RISE", "HV 13800 DELTA  LV 480Y/277"], "at": (0.62, 0.42), "w": 0.26}}, "superintendent",
     "Transformer yard. TX one is finally set on its pad. Nameplate says three thousand K V A. That one's good now.", "VERIFIED_MATCH TX-1"),
    (17, "swgr", (0.0, 0.0, 1.0, 1.0), {"labels": [{"kind": "label", "lines": ["SWBD-1A", "4000A 480Y/277V"], "at": (0.20, 0.22), "w": 0.18, "rot": 0}]}, "superintendent",
     "Main electrical room one eleven. Switchboard one A, landed and ready for terminations.", "SWBD-1A re-observed"),
    (20, "pdu", (0.0, 0.0, 1.0, 0.85), {"cover": (0.22, 0.00, 0.78, 0.13), "labels": [{"kind": "label", "lines": ["PDU-2B", "LIEBERT PPC 500kVA"], "at": (0.50, 0.13), "w": 0.36, "rot": 0}]}, "superintendent",
     "Hall one oh two. This is PDU two B, tag's clear on this one, sitting where the drawing has it.", "VERIFIED_MATCH PDU-2B in L1-DH-102"),
    (18, "ahu_beem", (0.30, 0.0, 1.0, 1.0), {"nameplate": {"tag": "CRAH-101-03", "mfr": "VERTIV / LIEBERT", "lines": ["MODEL CW114  DOWNFLOW", "S/N 2412-CW-60409"], "at": (0.35, 0.42), "w": 0.26}}, "superintendent",
     "And this one in one oh two is still CRAH one oh one dash oh three, the hall one unit. Still needs to move.", "WRONG_LOCATION CRAH-101-03 re-observed (already raised on cap_029)"),
]

# ------------------------------------------------------------------ queries (answer keys)
QUERIES = [
    {"query_tool": "where_is", "args": {"query": "CH-4B", "as_of": "2027-03-01T12:00:00-05:00"},
     "expected": {"code": "LOCATED", "entity_tag": "CH-4B", "room_id": "WH-BAY-02", "evidence_capture_ids": ["cap_001", "cap_002"]}},
    {"query_tool": "where_is", "args": {"query": "CH-4B", "as_of": "2027-03-05T12:00:00-05:00"},
     "expected": {"code": "LOCATED", "entity_tag": "CH-4B", "room_id": "SITE-LAYDOWN-A", "evidence_capture_ids": ["cap_015"],
                  "history_room_ids": ["WH-BAY-02", "SITE-LAYDOWN-A"]}},
    {"query_tool": "where_is", "args": {"query": "CH-4B", "as_of": "2027-03-10T18:00:00-05:00"},
     "expected": {"code": "LOCATED", "entity_tag": "CH-4B", "room_id": "L3-MECH-302", "evidence_capture_ids": ["cap_025", "cap_035"],
                  "history_room_ids": ["WH-BAY-02", "SITE-LAYDOWN-A", "L3-MECH-302"]}},
    {"query_tool": "where_is", "args": {"query": "the big Trane unit", "as_of": "2027-03-10T18:00:00-05:00"},
     "expected": {"status": "needs_human", "candidate_tags": ["CH-4A", "CH-4B", "CH-4C"],
                  "note": "description alone matches every Trane chiller; a system may also resolve via the 3/4 meeting nickname to CH-4B"}},
    {"query_tool": "where_is", "args": {"query": "UPS-2B", "as_of": "2027-03-04T18:00:00-05:00"},
     "expected": {"code": "LOCATED", "entity_tag": "UPS-2B", "room_id": "WH-BAY-03", "evidence_capture_ids": ["cap_014"]}},
    {"query_tool": "where_is", "args": {"query": "UPS-2B", "as_of": "2027-03-10T18:00:00-05:00"},
     "expected": {"code": "LOCATED", "entity_tag": "UPS-2B", "room_id": "L2-UPS-202", "evidence_capture_ids": ["cap_034"],
                  "history_room_ids": ["WH-BAY-03", "L2-UPS-202"]}},
    {"query_tool": "where_is", "args": {"query": "TX-1", "as_of": "2027-03-06T12:00:00-05:00"},
     "expected": {"code": "LOCATED", "entity_tag": "TX-1", "room_id": "SITE-LAYDOWN-A", "evidence_capture_ids": ["cap_019"]}},
    {"query_tool": "where_is", "args": {"query": "TX-1", "as_of": "2027-03-10T18:00:00-05:00"},
     "expected": {"code": "LOCATED", "entity_tag": "TX-1", "room_id": "SITE-YARD-TX", "evidence_capture_ids": ["cap_030"],
                  "history_room_ids": ["SITE-LAYDOWN-A", "SITE-YARD-TX"]}},
    {"query_tool": "where_is", "args": {"query": "VFD-CT-3", "as_of": "2027-03-10T18:00:00-05:00"},
     "expected": {"status": "no_match", "note": "observed in SITE-LAYDOWN-A (cap_009) but not a project entity; a system may report the observation with needs_human, never a planned tag"}},
    {"query_tool": "what_was_decided", "args": {"topic": "CH-4B"},
     "expected": {"decisions": [{"subject_tag": "CH-4B", "change": "relocate", "from_room_id": "L4-MECH-402", "to_room_id": "L3-MECH-302",
                                 "by_role": "superintendent", "capture_id": "cap_016", "active": True}]}},
    {"query_tool": "what_was_decided", "args": {"topic": "PDU-2B"},
     "expected": {"decisions": [
         {"subject_tag": "PDU-2B", "change": "relocate", "from_room_id": "L1-DH-102", "to_room_id": "L1-DH-101", "by_role": "superintendent", "capture_id": "cap_007", "active": False, "superseded_by_capture_id": "cap_016"},
         {"subject_tag": "PDU-2B", "change": "keep_as_drawn", "to_room_id": "L1-DH-102", "by_role": "superintendent", "capture_id": "cap_016", "active": True}]}},
    {"query_tool": "what_was_decided", "args": {"topic": "CRAH-102-02"},
     "expected": {"needs_human": True, "decisions": [
         {"subject_tag": "CRAH-102-02", "change": "return_to_vendor", "by_role": "mep_coordinator", "capture_id": "cap_016", "active": True},
         {"subject_tag": "CRAH-102-02", "change": "keep_and_install", "to_room_id": "L1-DH-102", "by_role": "mechanical_foreman", "capture_id": "cap_018", "active": True}],
                  "finding_code": "CONFLICTING_DECISIONS"}},
    {"query_tool": "what_was_decided", "args": {"room_id": "L3-MECH-302"},
     "expected": {"decisions": [{"subject_tag": "CH-4B", "change": "relocate", "to_room_id": "L3-MECH-302", "capture_id": "cap_016", "active": True}]}},
    {"query_tool": "verify_location", "args": {"room_id": "L1-DH-102", "as_of": "2027-03-08T18:00:00-05:00"},
     "expected": {"finding_codes": ["WRONG_LOCATION", "AMBIGUOUS_IDENTITY"], "subject_tags": ["CRAH-101-03"]}},
    {"query_tool": "verify_location", "args": {"room_id": "L3-MECH-302", "as_of": "2027-03-07T18:00:00-05:00"},
     "expected": {"finding_codes": ["DECISION_NOT_IN_SYSTEM"], "subject_tags": ["CH-4B"], "not_codes": ["WRONG_LOCATION"]}},
    {"query_tool": "verify_location", "args": {"room_id": "L3-MECH-301", "as_of": "2027-03-07T18:00:00-05:00"},
     "expected": {"finding_codes": ["VERIFIED_MATCH"], "subject_tags": ["P-CHW-1"], "not_codes": ["WRONG_LOCATION"]}},
    {"query_tool": "site_snapshot", "args": {"as_of": "2027-03-03T18:00:00-05:00", "room_id": "L3-MECH-302"},
     "expected": {"observed_equipment_tags": [], "note": "before the walk, nothing observed in 302"}},
    {"query_tool": "site_snapshot", "args": {"as_of": "2027-03-08T18:00:00-05:00", "room_id": "L3-MECH-302"},
     "expected": {"observed_equipment_tags": ["CH-4B"]}},
]

# meeting decisions (turn indices into MEETING, 0-based) -> written to truth/meeting_cap_016.json with timings
MEETING_DECISIONS = [
    {"id": "D2", "turns": [2, 3, 6], "subject_tag": "CH-4B", "change": "relocate", "from_room_id": "L4-MECH-402",
     "to_room_id": "L3-MECH-302", "by_role": "superintendent"},
    {"id": "D3", "turns": [11, 13], "subject_tag": "PDU-2B", "change": "keep_as_drawn", "to_room_id": "L1-DH-102",
     "by_role": "superintendent", "supersedes": "D1 (cap_007)"},
    {"id": "D4", "turns": [15, 16], "subject_tag": "CRAH-102-02", "change": "return_to_vendor", "by_role": "mep_coordinator"},
]
# decisions made in voice notes
VOICE_DECISIONS = {
    "cap_007": {"id": "D1", "subject_tag": "PDU-2B", "change": "relocate", "from_room_id": "L1-DH-102", "to_room_id": "L1-DH-101",
                "by_role": "superintendent", "superseded_by": "D3 (cap_016)"},
    "cap_018": {"id": "D5", "subject_tag": "CRAH-102-02", "change": "keep_and_install", "to_room_id": "L1-DH-102",
                "by_role": "mechanical_foreman", "conflicts_with": "D4 (cap_016)"},
}
VIDEO_SEGMENT_TRUTH = [
    {"room_id": "SITE-YARD-GEN", "tags": ["GEN-01", "GEN-02", "GEN-03"]},
    {"room_id": "SITE-YARD-TX", "tags": ["TX-1"]},
    {"room_id": "L1-ELEC-111", "tags": ["SWBD-1A"]},
    {"room_id": "L1-DH-102", "tags": ["PDU-2B"]},
    {"room_id": "L1-DH-102", "tags": ["CRAH-101-03"]},
]
WHITEBOARDS = {
    "lookahead": {"style": "whiteboard", "lines": [
        ("k", 1.25, "3 WK LOOKAHEAD  -  wk of 3/8"),
        ("k", 1.0, "L4   CH-4A  set in 401  OK 3/9"),
        ("r", 1.0, "     CH-4B  -> MECH 302 per walk 3/4   RFI ??"),
        ("k", 1.0, "     CH-4C  @ factory - no ship date"),
        ("b", 1.0, "DH-102  PDU-2A / PDU-2B  as drawn (busway Mon)"),
        ("r", 1.0, "        CRAH-102-02  RMA? KEEP?  -> ask PM"),
        ("b", 1.0, "YARD  GEN-03 pad 3 cure -> 3/8"),
        ("k", 1.0, "      TX-1 on pad OK"),
        ("r", 1.0, "UPS-2B still @ WH bay 3 !!"),
    ]},
    "transfer_note": {"style": "legal_pad", "lines": [
        ("b", 1.0, "3/10   7:30a"),
        ("b", 1.0, "WH Bay 3  ->  SITE"),
        ("b", 1.0, "1 crate   UPS-2B"),
        ("b", 0.9, "(Schneider Galaxy VX 1250kW)"),
        ("b", 1.0, "PO 30123"),
        ("b", 1.0, "Truck #14 -> L2 UPS Rm B (202)"),
        ("b", 0.9, "   - wh lead"),
    ]},
}
