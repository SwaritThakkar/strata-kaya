"""The one step-template library: every element type's ordered steps, for every trade.

Two kinds of entries share this file and the same step graph (strata/deps.py `topo`, `frontier_ids`):
- Equipment chains (B2, unchanged): TEMPLATES / TYPE_TEMPLATE, one per equipment family, with Cx levels and
  ITP hold / witness points. strata/deps.py builds these from the schedule and the graph.
- Trade templates (Build Steps, internal/plans/10_build_steps.md): TRADE_TEMPLATES, one per element type
  (footing, column, beam, wall, trench...). strata/build_steps.py builds these from planned/elements.csv and links
  them to each other and to the equipment chains through planned/rules.csv.

Every hold, wait and count below comes from a published rule; RULES cites it. Waits marked "project spec" are
the specification value for this job (the code gives a minimum or leaves it to the engineer of record). Generic
only: no project strings.
"""

from __future__ import annotations

# (step, Cx level, ITP point, default owner, proof kind, report type)

TEMPLATES: dict[str, dict] = {
    "pad_mounted": {"outdoor_storage_ok": True, "site": "pad_cured", "steps": [
        ("pad_cured", None, None, "superintendent", "document_report", "cylinder break report at or above design strength"),
        ("submittal_ok", None, None, "project_engineer", "record_change", None),
        ("delivered", "L2", None, "receiving_clerk", "photo_room", None),
        ("set", None, None, "rigging_crew", "photo_serial_room", None),
        ("anchored", None, None, "rigging_crew", "document_report", "anchor inspection / torque log"),
        ("inspected_L2", "L2", "hold", "commissioning_agent", "document_report", "L2 inspection report"),
        ("connected", "L3", "witness", "electrical_foreman", "document_report", "termination report"),
        ("tested", "L4", "hold", "commissioning_agent", "document_report", "load-bank / functional test report"),
        ("energized", None, "gate", "superintendent", "signed_permit", "energization permit + LOTO removal")]},
    "indoor_electrical": {"outdoor_storage_ok": False, "site": "room_ready", "steps": [
        ("room_ready", None, None, "superintendent", "photo_room", None),
        ("submittal_ok", None, None, "project_engineer", "record_change", None),
        ("delivered", "L2", None, "receiving_clerk", "photo_room", None),
        ("set", None, None, "rigging_crew", "photo_serial_room", None),
        ("anchored", None, None, "rigging_crew", "document_report", "anchor inspection / torque log"),
        ("inspected_L2", "L2", "hold", "commissioning_agent", "document_report", "L2 inspection report"),
        ("connected", "L3", "witness", "electrical_foreman", "document_report", "termination report"),
        ("tested", "L4", "hold", "commissioning_agent", "document_report", "megger / IR report"),
        ("energized", None, "gate", "superintendent", "signed_permit", "energization permit + LOTO removal")]},
    "battery_cabinet": {"outdoor_storage_ok": False, "site": "room_ready", "steps": [
        ("room_ready", None, None, "superintendent", "photo_room", None),
        ("submittal_ok", None, None, "project_engineer", "record_change", None),
        ("delivered", "L2", None, "receiving_clerk", "photo_room", None),
        ("set", None, None, "rigging_crew", "photo_serial_room", None),
        ("anchored", None, None, "rigging_crew", "document_report", "anchor inspection / torque log"),
        ("inspected_L2", "L2", "hold", "commissioning_agent", "document_report", "L2 inspection report"),
        ("connected", None, None, "electrical_foreman", "document_report", "termination report"),
        ("tested", "L4", "hold", "commissioning_agent", "document_report", "battery acceptance test report")]},
    "mechanical": {"outdoor_storage_ok": False, "site": "room_ready", "steps": [
        ("room_ready", None, None, "superintendent", "photo_room", None),
        ("submittal_ok", None, None, "project_engineer", "record_change", None),
        ("delivered", "L2", None, "receiving_clerk", "photo_room", None),
        ("set", None, None, "rigging_crew", "photo_serial_room", None),
        ("anchored", None, None, "rigging_crew", "document_report", "anchor inspection / torque log"),
        ("inspected_L2", "L2", "hold", "commissioning_agent", "document_report", "L2 inspection report"),
        ("connected", "L3", "witness", "mechanical_foreman", "document_report", "pipe + power report"),
        ("tested", "L4", "hold", "commissioning_agent", "document_report", "functional test report"),
        ("first_start", None, "gate", "superintendent", "signed_permit", "first start permit + LOTO removal")]},
}
TYPE_TEMPLATE = {"generator": "pad_mounted", "transformer": "pad_mounted", "mv_switchgear": "indoor_electrical",
                 "lv_switchboard": "indoor_electrical", "ats": "indoor_electrical", "ups": "indoor_electrical",
                 "pdu": "indoor_electrical", "busway": "indoor_electrical", "battery_cabinet": "battery_cabinet",
                 "chiller": "mechanical", "crah": "mechanical", "pump": "mechanical"}

# ---------------------------------------------------------------- trade rules (cited)
RULES: dict[str, dict] = {
    "osha_752a1": {"cite": "OSHA 29 CFR 1926.752(a)(1)",
                   "plain": "No steel goes on a footing until its concrete has reached 75% of design strength "
                            "(a cylinder test proves it)."},
    "osha_755a1": {"cite": "OSHA 29 CFR 1926.755(a)(1)",
                   "plain": "Every column is anchored by at least 4 anchor rods."},
    "osha_752b": {"cite": "OSHA 29 CFR 1926.752(a)(2); AISC 303 §7.5",
                  "plain": "The anchor rods are surveyed (position and projection) before a column is set; any "
                           "repair needs the engineer of record."},
    "osha_756a1": {"cite": "OSHA 29 CFR 1926.756(a)(1)",
                   "plain": "A beam is not released from the crane until at least 2 bolts per connection are in, "
                            "wrench-tight."},
    "osha_754e": {"cite": "OSHA 29 CFR 1926.754(e); 1926.760",
                  "plain": "Metal deck goes on only after the beams under it are bolted up; lay it tight and "
                           "fasten it right away."},
    "osha_651k": {"cite": "OSHA 29 CFR 1926.651(k)",
                  "plain": "A competent person inspects the open trench every day before anyone works in it."},
    "compaction": {"cite": "ASTM D1557 / D6938 (project spec: 95% modified Proctor)",
                   "plain": "The trench subgrade is compaction-tested and logged before anything is backfilled."},
    "ibc_1705_3": {"cite": "IBC 1705.3; ACI 318-19 §26.13",
                   "plain": "Rebar is inspected and signed before the pour (hold point)."},
    "aci_308": {"cite": "ACI 308R / ACI 347R (project spec: 7 days)",
                "plain": "Forms stay on for the 7-day cure; stripping early needs the engineer's OK and a "
                         "strength test."},
    "ibc_1705_2": {"cite": "IBC 1705.2; AISC 360 Chapter N",
                   "plain": "Bolted connections are inspected by the special inspector (hold point)."},
    "ibc_110": {"cite": "IBC 110.1 / 110.3; NEC 110.3",
                "plain": "Rough-in inside a wall stays visible until the inspector approves it: no board before "
                         "sign-off."},
    "pressure": {"cite": "ASME B31.9 §937 (hydrostatic 1.5 x design pressure)",
                 "plain": "Pipe is pressure-tested and inspected before insulation or connection."},
    "megger": {"cite": "NETA ATS 7.3.2 (insulation resistance)",
               "plain": "Conductors and raceways are tested before the inspection."},
    "astm_c840": {"cite": "ASTM C840 §§19-21; joint-compound maker's data (24 h dry)",
                  "plain": "Each plaster / compound coat dries 24 h before sanding and priming."},
    "energize": {"cite": "NFPA 70E §120; company LOTO procedure",
                 "plain": "Energizing is a sign-off gate: only the authorized person's signature releases it."},
}

# Trade template step: name, label (what the crew does), owner role, proof kind, report, ITP (None|hold),
# day offset from the element's start, wait (days after the previous step before this one may start),
# words heard or read on site that say this step happened, rule id.
TRADE_TEMPLATES: dict[str, dict] = {
    "trench": {"trade": "earthworks", "steps": [
        ("stake_out", "stake out", "civil_foreman", "photo_room", None, None, 0, 0, ("staked",), None),
        ("excavate", "excavate", "civil_foreman", "photo_room", None, None, 1, 0, ("excavated", "dug"), "osha_651k"),
        ("compaction_test", "compaction test", "special_inspector", "document_report", "compaction test report",
         None, 3, 0, ("compaction test", "proctor", "density test"), "compaction"),
        ("inspected", "trench inspection", "special_inspector", "document_report", "trench inspection", "hold", 7, 0,
         ("trench inspected", "trench signed"), "osha_651k"),
        ("backfill", "backfill", "civil_foreman", "photo_room", None, None, 8, 0, ("backfill",), "compaction")]},
    "footing": {"trade": "concrete", "steps": [
        ("excavate", "excavate", "civil_foreman", "photo_room", None, None, 0, 0, ("excavated",), None),
        ("blinding", "blinding", "concrete_foreman", "photo_room", None, None, 1, 0, ("blinding",), None),
        ("rebar", "rebar", "concrete_foreman", "photo_room", None, None, 2, 0, ("rebar tied", "rebar placed"), None),
        ("formwork", "formwork", "concrete_foreman", "photo_room", None, None, 3, 0, ("forms set", "formwork up"), None),
        ("rebar_inspection", "rebar inspection", "special_inspector", "document_report", "rebar inspection report",
         "hold", 4, 0, ("rebar inspection", "rebar inspected"), "ibc_1705_3"),
        ("pour", "pour", "concrete_foreman", "document_report", "pour ticket", None, 4, 0, ("poured",), None),
        ("strip", "strip forms", "concrete_foreman", "photo_room", None, None, 11, 7,
         ("stripped", "strip forms", "forms off"), "aci_308"),
        ("cylinder_test", "cylinder test (75% before steel)", "special_inspector", "document_report",
         "cylinder break report at or above 75% of design strength", None, 11, 0,
         ("cylinder", "break test", "7-day break"), "osha_752a1")]},
    "pad": {"trade": "concrete", "steps": [
        ("subgrade", "subgrade compaction", "civil_foreman", "document_report", "compaction test report", None, 0, 0,
         ("subgrade",), "compaction"),
        ("rebar", "rebar", "concrete_foreman", "photo_room", None, None, 1, 0, ("rebar tied",), None),
        ("formwork", "formwork", "concrete_foreman", "photo_room", None, None, 1, 0, ("forms set",), None),
        ("rebar_inspection", "rebar inspection", "special_inspector", "document_report", "rebar inspection report",
         "hold", 2, 0, ("rebar inspection",), "ibc_1705_3"),
        ("pour", "pour", "concrete_foreman", "document_report", "pour ticket", None, 2, 0, ("poured",), None),
        ("strip", "strip forms", "concrete_foreman", "photo_room", None, None, 9, 7, ("stripped", "forms off"),
         "aci_308"),
        ("cylinder_test", "cylinder test", "special_inspector", "document_report",
         "cylinder break report at or above design strength", None, 9, 0, ("cylinder", "break test"), "aci_308")]},
    "anchor_rods": {"trade": "steel", "steps": [
        ("set_rods", "set 4 anchor rods in the form", "steel_foreman", "photo_room", None, None, 0, 0,
         ("anchor rods set",), "osha_755a1"),
        ("survey", "anchor-rod survey", "project_engineer", "document_report", "anchor rod survey (4 rods)", None, 10,
         0, ("survey",), "osha_752b")]},
    "column": {"trade": "steel", "steps": [
        ("set", "set column", "steel_foreman", "photo_serial_room", None, None, 0, 0, ("column set", "erected"),
         "osha_752a1"),
        ("plumb", "plumb", "steel_foreman", "document_report", "plumb survey", None, 1, 0, ("plumbed",), None),
        ("bolt_up", "bolt-up", "steel_foreman", "document_report", "bolt-up log", None, 2, 0, ("bolted up",),
         "osha_756a1"),
        ("inspected", "connection inspection", "special_inspector", "document_report", "bolting inspection report",
         "hold", 4, 0, ("connections inspected",), "ibc_1705_2")]},
    "grout": {"trade": "concrete", "steps": [
        ("grout", "grout the base plate", "concrete_foreman", "photo_room", None, None, 0, 0, ("grouted",), None),
        ("cured", "grout cure", "concrete_foreman", "confirm", None, None, 1, 1, ("grout cured",), "aci_308")]},
    "beam": {"trade": "steel", "steps": [
        ("set", "set beam (check the piece mark)", "steel_foreman", "photo_serial_room", None, None, 0, 0,
         ("beam set", "piece mark", "set beam"), None),
        ("two_bolts", "2 bolts per connection, then release the crane", "steel_foreman", "confirm", None, None, 0, 0,
         ("two bolts", "released"), "osha_756a1"),
        ("bolt_up", "full bolt-up", "steel_foreman", "document_report", "bolt-up log", None, 1, 0, ("bolted up",),
         None),
        ("inspected", "connection inspection", "special_inspector", "document_report", "bolting inspection report",
         "hold", 2, 0, ("connections inspected",), "ibc_1705_2")]},
    "deck": {"trade": "steel", "steps": [
        ("land", "land deck bundles", "steel_foreman", "photo_room", None, None, 0, 0, ("deck landed",), "osha_754e"),
        ("fasten", "spread and fasten deck", "steel_foreman", "photo_room", None, None, 1, 0, ("deck fastened",),
         "osha_754e"),
        ("inspected", "deck inspection", "special_inspector", "document_report", "deck fastening inspection", "hold",
         2, 0, ("deck inspected",), "ibc_1705_2")]},
    "conduit": {"trade": "mep", "steps": [
        ("rough_in", "rough-in", "electrical_foreman", "photo_room", None, None, 0, 0, ("roughed in", "rough-in done"),
         None),
        ("test", "megger / continuity test", "electrical_foreman", "document_report", "insulation resistance report",
         None, 2, 0, ("megger", "continuity"), "megger"),
        ("inspected", "rough-in inspection", "special_inspector", "document_report", "rough-in inspection", "hold", 6,
         0, ("rough-in inspection passed", "rough-in signed"), "ibc_110")]},
    "pipe": {"trade": "mep", "steps": [
        ("rough_in", "pipe rough-in", "mechanical_foreman", "photo_room", None, None, 0, 0, ("piped",), None),
        ("pressure_test", "pressure test", "mechanical_foreman", "document_report", "hydrostatic test report", None, 4,
         0, ("pressure test", "hydro test"), "pressure"),
        ("inspected", "pipe inspection", "special_inspector", "document_report", "pipe inspection", "hold", 5, 0,
         ("pipe inspected",), "pressure"),
        ("insulate", "insulate", "mechanical_foreman", "photo_room", None, None, 6, 0, ("insulated",), "pressure")]},
    "duct_bank": {"trade": "mep", "steps": [
        ("place_conduit", "place conduits in the trench", "electrical_foreman", "photo_room", None, None, 0, 0,
         ("conduits placed",), None),
        ("mandrel", "mandrel test", "electrical_foreman", "document_report", "mandrel test log", None, 1, 0,
         ("mandrel",), "megger"),
        ("inspected", "duct-bank inspection", "special_inspector", "document_report", "duct bank inspection", "hold", 3,
         0, ("duct bank inspected",), "ibc_110"),
        ("encase", "concrete encase", "concrete_foreman", "photo_room", None, None, 3, 0, ("encased",), None)]},
    "wall": {"trade": "drywall", "steps": [
        ("framing", "framing", "drywall_foreman", "photo_room", None, None, 0, 0, ("framed", "studs up"), None),
        ("board", "hang board (close-in)", "drywall_foreman", "photo_room", None, None, 8, 0,
         ("board hung", "boarded", "sheetrock", "drywall up"), "ibc_110"),
        ("tape", "tape", "drywall_foreman", "photo_room", None, None, 9, 0, ("taped",), None),
        ("plaster", "plaster / compound coats", "drywall_foreman", "photo_room", None, None, 10, 0, ("plastered",
         "skim coat"), "astm_c840"),
        ("sand", "sand", "drywall_foreman", "photo_room", None, None, 11, 1, ("sanded",), "astm_c840"),
        ("prime", "prime", "drywall_foreman", "photo_room", None, None, 12, 0, ("primed",), None),
        ("paint", "paint", "drywall_foreman", "photo_room", None, None, 13, 0, ("painted",), None)]},
}
TRADES = {"earthworks": "Earthworks", "concrete": "Concrete", "steel": "Steel", "mep": "MEP",
          "drywall": "Drywall / plaster", "equipment": "Equipment"}
EQUIPMENT_RULES = {"inspected_L2": "ibc_1705_2", "energized": "energize", "first_start": "energize",
                   "pad_cured": "aci_308"}


def library() -> list[dict]:
    """Every element type in the one library: the trade templates and the equipment chains."""
    out = [{"type": k, "trade": v["trade"], "steps": [s[0] for s in v["steps"]]} for k, v in TRADE_TEMPLATES.items()]
    out += [{"type": k, "trade": "equipment", "steps": [s[0] for s in v["steps"]]} for k, v in TEMPLATES.items()]
    return out
