"""Engine tests on a synthetic project built here (tags, rooms and wording are not from any demo bundle).

Captures go through the real pipeline (Strata.ingest_capture) with the stub provider reading hand-written
extraction fixtures, so resolution, location, decisions, diff rules and the store are all exercised.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from strata.extract.models import Extraction, XSegment
from strata.extract.runner import Extractor
from strata.extract.slipparse import parse_receipt_note
from strata.extract.textparse import classify_action
from strata.extract.timefix import normalize_times
from strata.graph.store import GraphStore
from strata.resolve.entity import EquipProfile, Mention, resolve
from strata.schema import Edge, EdgeType, Envelope, Layer, Node, NodeType
from strata.service import Strata

T0 = datetime(2031, 5, 5, 8, 0, tzinfo=timezone.utc)


def _csv(path: Path, header: str, rows: list[str]):
    path.write_text(header + "\n" + "\n".join(rows) + "\n")


@pytest.fixture()
def proj(tmp_path: Path):
    d = tmp_path / "zeta"
    (d / "planned" / "drawings").mkdir(parents=True)
    (d / "captures").mkdir()
    (d / "project.json").write_text(json.dumps({"id": "zeta", "name": "Zeta Lab", "timezone": "UTC",
                                                "sim_start": "2031-05-05T07:00:00", "levels": [{"id": "B1", "name": "Basement"}]}))
    P = d / "planned"
    _csv(P / "rooms.csv", "room_id,level_id,name,kind,drawing_sheet,svg_element_id,x,y",
         ["B1-PUMP-11,B1,Pump Bay 11,room,,,10,10", "B1-FAN-12,B1,Fan Room 12,room,,,20,10",
          "B1-YARD,B1,Service Yard,yard,,,30,10", "B1-GATE,B1,Gate,gate,,,40,10",
          "B1-YARD2,B1,Service Yard East,yard,,,50,10"])
    _csv(P / "equipment.csv", "tag,type,manufacturer,model,attributes_json,room_id,submittal_id,po_number,po_line,activity_id",
         ['PMP-1,pump,Acme Pumps,AP-200,"{""hp"": 20}",B1-PUMP-11,S-1,PO-9,1,K-2',
          'PMP-2,pump,Acme Pumps,AP-200,"{""hp"": 20}",B1-PUMP-11,S-2,PO-9,1,K-2',
          'FAN-7,fan,Breezeco,BX-90,"{""cfm"": 9000}",B1-FAN-12,S-3,PO-8,1,K-4',
          'GNR-Q1-09,generator,Voltix,VG-500,"{""kw"": 500}",B1-YARD,S-1,PO-9,1,'])
    _csv(P / "po_lines.csv", "po_number,line,vendor,description,manufacturer,model,qty,uom,tags,required_on_site,status",
         ["PO-9,1,Acme,End suction pump 20 hp,Acme Pumps,AP-200,2,ea,PMP-1;PMP-2,2031-05-06,open",
          "PO-8,1,Breezeco,Inline fan 9000 cfm,Breezeco,BX-90,5,ea,FAN-7,2031-05-06,open"])
    _csv(P / "submittals.csv", "submittal_id,tag,rev,status,date,attributes_json",
         ["S-1,PMP-1,1,approved,2031-04-01,{}", "S-2,PMP-2,1,approved_as_noted,2031-04-01,{}",
          "S-3,FAN-7,0,revise_resubmit,2031-04-02,{}"])
    _csv(P / "schedule.csv", "activity_id,name,room_id,start,finish,predecessors,status",
         ["K-1,Fan room curb,B1-FAN-12,2031-05-01,2031-06-30,,in_progress", "K-2,Set pumps,B1-PUMP-11,2031-05-05,2031-05-06,,not_started",
          "K-4,Set fan,B1-FAN-12,2031-05-07,2031-05-08,K-1,not_started"])
    _csv(P / "deliveries.csv", "delivery_id,po_number,expected_date,gate,status",
         ["D-1,PO-9,2031-05-05,B1-GATE,expected", "D-2,PO-8,2031-05-05,B1-GATE,expected"])
    fx = tmp_path / "fx"
    fx.mkdir()
    s = Strata(d, db_path=tmp_path / "t.db", provider="stub")
    s.extractor = Extractor("stub", fixtures_dir=fx)
    s.load_planned()
    s._fx = fx
    return s


def cap(s: Strata, name: str, kind: str, minutes: int, ext: dict, hint: str | None = None, src: str = "qr_door_tag") -> Envelope:
    f = s.project_dir / "captures" / name
    f.write_bytes(name.encode() * 8)  # unique bytes per capture
    (s._fx / f"{name}.json").write_text(json.dumps(ext))
    man = s.project_dir / "captures" / "manifest.jsonl"
    with open(man, "a") as fh:
        fh.write(json.dumps({"capture_id": name.split(".")[0], "sim_time": (T0 + timedelta(minutes=minutes)).isoformat(),
                             "kind": kind, "file": name, "device_id": "dev-x", "location_hint": hint,
                             "hint_source": src if hint else None, "note": None}) + "\n")
    return s.ingest_capture(name)


def fval(v, c=0.9, bbox=(0.1, 0.1, 0.3, 0.2)):
    return {"value": v, "confidence": c, "loc": {"bbox": list(bbox)}}


def item(tag=None, state="installed", **kw):
    d = {"tag": fval(tag) if tag else None, "state": fval(state), "loc": {"bbox": [0.05, 0.05, 0.6, 0.6]}, "confidence": 0.9}
    d.update({k: fval(v) if isinstance(v, str) else v for k, v in kw.items()})
    return d


def codes(s: Strata, states=None) -> set[tuple]:
    return {(f.code.value, f.subject.tag if f.subject else None) for f in s.store.findings(states=states)}


# ------------------------------------------------------------------ graph layer

def test_bitemporal_as_of_and_invalidation_never_deletes():
    st = GraphStore(":memory:")
    t1, t2, t3 = T0, T0 + timedelta(hours=1), T0 + timedelta(hours=2)
    for nid in ("a", "b"):
        st.add_node(Node(id=nid, type=NodeType.room, layer=Layer.planned, label=nid, recorded_at=t1))
    st.add_edge(Edge(id="e1", type=EdgeType.located_in, src="a", dst="b", layer=Layer.planned, recorded_at=t1))
    st.invalidate_edge("e1", valid_to=t2, invalidated_by="dec:x", recorded_at=t3)  # learned an hour late
    assert [e.id for e in st.edges(as_of=t1 + timedelta(minutes=30))] == ["e1"]
    assert [e.id for e in st.edges(as_of=t2 + timedelta(minutes=30))] == ["e1"]  # not yet known at that time
    assert st.edges(as_of=t3 + timedelta(minutes=1)) == []
    e = st.get_edge("e1")
    assert e is not None and e.invalidated_by == "dec:x" and e.valid_to == t2  # kept, with its end
    assert st.edges(as_of=t1 - timedelta(minutes=1)) == []  # not recorded yet


def test_planned_layer_has_evidence_and_is_idempotent(proj):
    again = proj.load_planned()
    assert again.graph_delta.nodes_added == []
    for n in proj.store.nodes(layer=Layer.planned):
        assert n.evidence_ids, n.id
    for ev in proj.store.all_evidence():
        assert (proj.project_dir / ev.source).is_file()


# ------------------------------------------------------------------ location + verdicts + idempotency

def test_verified_wrong_location_signage_beats_beacon_and_replay_is_idempotent(proj):
    env = cap(proj, "p1.jpg", "photo", 0, {"items": [item("PMP-1")], "texts": [
        {"text": "PUMP BAY 11", "role": "door_tag", "confidence": 0.95, "loc": {"bbox": [0.7, 0.1, 0.9, 0.2]}}]},
        hint="B1-FAN-12", src="ble_beacon")
    assert ("VERIFIED_MATCH", "PMP-1") in codes(proj)
    assert any("trusting signage" in r for r in env.timeline[0]["location_reasons"])
    cap(proj, "p2.jpg", "photo", 10, {"items": [item("PMP-2")]}, hint="B1-FAN-12")
    assert ("WRONG_LOCATION", "PMP-2") in codes(proj)
    before = {f.id for f in proj.store.findings(states=None)}
    cap(proj, "p3.jpg", "photo", 20, {"items": [item("PMP-2")]}, hint="B1-FAN-12")  # same thing seen again
    proj.ingest_capture("p1.jpg")  # same file again
    proj.replay()
    assert {f.id for f in proj.store.findings(states=None)} == before  # no duplicates, stable ids
    obs = [n for n in proj.store.nodes(type=NodeType.observation) if n.props.get("source") == "item"]
    assert all(n.props.get("room_id") and n.props.get("loc_conf") is not None for n in obs)
    dep = proj.store.edges(type=EdgeType.depicts)
    assert dep and all(0 < e.confidence <= 1 and e.evidence_ids for e in dep)


def test_decision_supersedes_and_needs_site_confirmation(proj):
    cap(proj, "v1.wav", "voice", 0, {"segments": [{"t_start": 0, "t_end": 4, "text": "Superintendent here. Move P M P two to fan room 12 instead.", "confidence": 0.9}],
        "decisions": [{"action": "move", "quote": "Move P M P two to fan room 12 instead", "subject_mentions": ["P M P two"],
                       "to_location": "fan room 12", "confidence": 0.9, "loc": {"t_start": 1, "t_end": 4}}]})
    assert not any(c == "DECISION_NOT_IN_SYSTEM" for c, _ in codes(proj))  # decided, not yet done on site
    planned = proj.store.edges(src="eq:PMP-2", type=EdgeType.specified_at, layer=Layer.planned)[0]
    assert planned.invalidated_by and planned.valid_to  # superseded, not deleted
    cap(proj, "p4.jpg", "photo", 30, {"items": [item("PMP-2")]}, hint="B1-FAN-12")
    got = codes(proj, ("active",))
    assert ("DECISION_NOT_IN_SYSTEM", "PMP-2") in got and ("WRONG_LOCATION", "PMP-2") not in got
    dec = [n for n in proj.store.nodes(type=NodeType.decision)][0]
    assert dec.props["speaker_role"] == "superintendent"


def test_conflicting_vs_reversal(proj):
    seg = lambda t: [{"t_start": 0, "t_end": 3, "text": t, "confidence": 0.9}]
    cap(proj, "v2.wav", "voice", 0, {"segments": seg("FAN-7 goes back to the vendor on an RMA."), "decisions": [
        {"action": "other", "quote": "FAN-7 goes back to the vendor on an RMA", "subject_mentions": ["FAN-7"], "speaker_role": "coordinator",
         "confidence": 0.9, "loc": {"t_start": 0, "t_end": 3}}]})
    cap(proj, "v3.wav", "voice", 60, {"segments": seg("We are keeping FAN-7, not shipping it back."), "decisions": [
        {"action": "other", "quote": "We are keeping FAN-7, not shipping it back", "subject_mentions": ["FAN-7"], "speaker_role": "foreman",
         "confidence": 0.9, "loc": {"t_start": 0, "t_end": 3}}]})
    assert ("CONFLICTING_DECISIONS", "FAN-7") in codes(proj)
    env = proj.what_was_decided(topic="FAN-7")
    assert env.needs_human and len(env.timeline) == 2


@pytest.mark.parametrize("choice, room", [("A", "B1-FAN-12"), ("B", "B1-PUMP-13")])
def test_disputed_move_waits_for_a_pick(proj, choice, room):
    with (proj.project_dir / "planned" / "rooms.csv").open("a", encoding="utf-8") as rows:
        rows.write("B1-PUMP-13,B1,Pump Bay 13,room,,,30,10\n")
    proj.load_planned()
    for minute, destination in enumerate(("fan room twelve", "pump bay thirteen")):
        quote = f"Move PMP-1 to {destination}."
        cap(proj, f"disputed{minute}.wav", "meeting", minute, {
            "segments": [{"t_start": 0, "t_end": 3, "text": quote, "confidence": 0.9}],
            "decisions": [{"action": "move", "quote": quote, "subject_mentions": ["PMP-1"],
                           "to_location": destination, "confidence": 0.9, "loc": {"t_start": 0, "t_end": 3}}],
        })
    cap(proj, "disputed_plate.jpg", "nameplate", 5, {"items": [item("PMP-1")]}, hint="B1-PUMP-13")
    history = proj.what_was_decided(topic="PMP-1")
    conflict = next(f for f in history.findings if f.code.value == "CONFLICTING_DECISIONS")
    assert history.needs_human
    assert {row["status"] for row in history.timeline} == {"conflicting"}
    assert ("DECISION_NOT_IN_SYSTEM", "PMP-1") not in codes(proj)
    located = proj.where_is("PMP-1")
    assert located.needs_human and not located.findings[0].expected
    assert located.findings[0].observed.values["room"] == "B1-PUMP-13"
    verified = proj.verify_location("B1-PUMP-13")
    assert verified.needs_human
    assert next(row for row in verified.timeline if row["tag"] == "PMP-1")["status"] == "location_disputed"
    assert proj.pick_decision(conflict.id, keep=choice, by_role="project_manager").status.value == "ok"
    assert proj.where_is("PMP-1").findings[0].expected.values["room"] == room


def test_tentative_discussion_does_not_create_an_active_move(proj):
    quote = "We might consider moving PMP-1 to fan room twelve if the duct clears. No decision today."
    cap(proj, "tentative_move.wav", "meeting", 0, {
        "segments": [{"t_start": 0, "t_end": 4, "text": quote, "confidence": 0.9}],
    })
    assert not proj.what_was_decided(topic="PMP-1").timeline
    assert classify_action(quote, "move", has_target=True) == "other"
    assert classify_action("Move PMP-1 to fan room twelve.", "move", has_target=True) == "move"


def test_counted_column_keeps_receipt_separate_from_shipped(proj):
    cells = [("LINE", 0.12, 0.30), ("DESCRIPTION", 0.31, 0.30), ("SHIPPED", 0.66, 0.30),
             ("COUNTED", 0.84, 0.30), ("1", 0.12, 0.40), ("End suction pump AP-200", 0.31, 0.40),
             ("2", 0.66, 0.40), ("1", 0.84, 0.40)]
    texts = [{"text": value, "confidence": 0.95, "loc": {"bbox": [x, y, x + 0.035, y + 0.02]}}
             for value, x, y in cells]
    env = cap(proj, "counted_slip.jpg", "slip", 0, {
        "document": {"po_number": fval("PO-9")}, "texts": texts,
    }, hint="B1-GATE")
    short = next(f for f in env.findings if f.code.value == "SHORT_SHIPMENT")
    assert short.observed.values == {"qty": 1.0, "shipped": 2.0}
    assert any(e.excerpt == "received_qty: 1" and e.id in short.observed.evidence_ids for e in env.evidence)
    receipt = proj.graph_context(po_lines=["po:PO-9#1"]).timeline[0]
    assert (receipt["received_qty"], receipt["shipped_qty"], receipt["ordered_qty"]) == (1, 2, 2)


def test_local_extraction_cache_round_trips_unicode(tmp_path, monkeypatch):
    from strata import config
    from strata.extract.models import XText
    from strata.graph.util import sha256_file

    source = tmp_path / "slip.jpg"
    source.write_bytes(b"synthetic slip")
    monkeypatch.setattr(config, "LOCAL_EXTRACT_CACHE_DIR", tmp_path / "reads")
    extractor = Extractor("local")
    raw = Extraction(kind="slip", prompt_version=config.PROMPT_VERSIONS["slip"], model="rapidocr",
                     source_sha256=sha256_file(source), texts=[XText(text="PO\uff1a PO-9", role="label")])
    monkeypatch.setattr(extractor._local_p(), "extract", lambda *args: raw)
    assert extractor.extract_file(source, "slip").texts == raw.texts
    assert Extractor("local").extract_file(source, "slip").texts == raw.texts


def test_shipments_short_from_handwriting_and_over(proj):
    hdr = [{"text": "DESCRIPTION", "confidence": 1, "loc": {"bbox": [0.2, 0.30, 0.3, 0.32]}},
           {"text": "SHIPPED", "confidence": 1, "loc": {"bbox": [0.7, 0.30, 0.78, 0.32]}}]
    row = lambda y, d, q: [{"text": d, "confidence": 0.95, "loc": {"bbox": [0.2, y, 0.5, y + 0.02]}},
                           {"text": q, "confidence": 0.95, "loc": {"bbox": [0.73, y, 0.75, y + 0.02]}}]
    footer = {"text": "RECEIVED", "confidence": 0.95, "loc": {"bbox": [0.52, 0.90, 0.67, 0.94]}}
    cap(proj, "s1.jpg", "slip", 0, {"document": {"po_number": fval("PO-9"), "notes": fval("RECEIVED 1 - ONE SHORT")},
                                     "texts": hdr + row(0.35, "End suction pump AP-200", "2") + [footer],
                                     "items": []}, hint="B1-GATE")
    cap(proj, "s2.jpg", "slip", 5, {"document": {"po_number": fval("PO-8")},
                                     "texts": hdr + row(0.35, "Inline fan BX-90", "7"), "items": []}, hint="B1-GATE")
    got = codes(proj)
    assert ("SHORT_SHIPMENT", None) in got and ("OVER_SHIPMENT", None) in got
    assert not any(c == "UNMATCHED_ITEM" for c, _ in got)  # slip lines matched their PO lines


def test_spec_approval_area_damage(proj):
    cap(proj, "n1.jpg", "nameplate", 0, {"items": [item("FAN-7", manufacturer="Breezeco", model="BX-90",
                                                         attributes=[{"name": "cfm", "value": "7000", "confidence": 0.9}])]},
        hint="B1-FAN-12")
    cap(proj, "y1.jpg", "photo", 5, {"items": [item("PMP-1", state="crated", damage=fval("crushed crate corner"))]},
        hint="B1-YARD")
    got = codes(proj)
    for c in ("SPEC_MISMATCH", "INSTALL_BEFORE_APPROVAL", "AREA_NOT_READY"):
        assert (c, "FAN-7") in got
    assert ("DAMAGED_ON_ARRIVAL", "PMP-1") in got
    assert ("VERIFIED_MATCH", "FAN-7") not in got  # problems on the same sighting are not a verified match


def test_unmatched_ambiguous_and_no_noise(proj):
    cap(proj, "u1.jpg", "photo", 0, {"items": [item("QZX-404"), item(None, state="staged"),
                                               item("PMP-?", state="staged")]}, hint="B1-PUMP-11")
    got = codes(proj)
    assert ("UNMATCHED_ITEM", None) in got and ("AMBIGUOUS_IDENTITY", None) in got
    titles = [f.title for f in proj.store.findings(states=None)]
    assert not any("empty mention" in t for t in titles)
    amb = next(f for f in proj.store.findings() if f.code.value == "AMBIGUOUS_IDENTITY")
    assert amb.needs_human and amb.human_question and {c.entity.tag for c in amb.candidates} >= {"PMP-1", "PMP-2"}


def test_evidence_integrity(proj):
    cap(proj, "p9.jpg", "photo", 0, {"items": [item("PMP-1")]}, hint="B1-PUMP-11")
    ids = {n.id for n in proj.store.nodes()}
    for f in proj.store.findings(states=None):
        assert all(n in ids for n in f.node_ids)
        for c in (f.expected, f.observed, f.decision):
            for eid in (c.evidence_ids if c else []):
                ev = proj.get_evidence(eid)
                assert proj.evidence_file(eid).is_file()
                assert any(getattr(ev.locator, k) is not None for k in ("bbox", "row", "t_start", "frame_ts", "svg_element_id", "page"))


# ------------------------------------------------------------------ resolution + retrieval

def test_resolution_confusables_ordinals_nicknames(proj):
    profs = proj.ingestor.equip_profiles(proj.now)
    assert resolve(Mention(tag="PMP-l"), profs).entity_id == "eq:PMP-1"  # l/1 confusable
    assert resolve(Mention(text="second pump"), profs).entity_id == "eq:PMP-2"
    r = resolve(Mention(text="the Acme unit"), profs)
    assert r.outcome == "ambiguous" and len(r.candidates) == 2  # two identical Acme pumps: ask, never pick
    assert resolve(Mention(tag="ZZ-12"), profs).outcome == "unmatched"


def test_spoken_teen_tag_applies_relocation(proj):
    # Add the one tag needed by this regression without changing the shared fixture.
    equipment = proj.project_dir / "planned" / "equipment.csv"
    with equipment.open("a", encoding="utf-8") as rows:
        rows.write("HWP-17A,pump,Acme Pumps,AP-200,{},B1-PUMP-11,S-1,,,\n")
    proj.load_planned()

    quote = "Move H W P seventeen A to fan room twelve instead of pump bay eleven."
    cap(proj, "teen_move.wav", "meeting", 0, {
        "segments": [{"t_start": 0, "t_end": 4, "text": quote, "confidence": 0.9}],
        "decisions": [{"action": "move", "quote": quote, "subject_mentions": ["H W P seventeen A"],
                       "to_location": "fan room twelve", "from_location": "pump bay eleven",
                       "confidence": 0.9, "loc": {"t_start": 0, "t_end": 4}}],
    })
    cap(proj, "teen_plate.jpg", "nameplate", 10, {"items": [item("HWP-17A")]}, hint="B1-FAN-12")

    findings = codes(proj)
    assert ("DECISION_NOT_IN_SYSTEM", "HWP-17A") in findings
    assert ("WRONG_LOCATION", "HWP-17A") not in findings


def test_resolve_reference_and_graph_context(proj):
    cap(proj, "p5.jpg", "photo", 0, {"items": [item("PMP-1")]}, hint="B1-PUMP-11")
    r = proj.resolve_reference("the Acme unit")
    assert r.needs_human and r.human_question and len(r.entities) == 2
    r2 = proj.resolve_reference("the Acme unit", context_entities=["PMP-1"])
    assert r2.entities[0].tag == "PMP-1"
    g = proj.graph_context(entities=["PMP-1"])
    kinds = {x["kind"] for x in g.timeline}
    assert {"planned", "observed", "finding"} <= kinds
    ev_ids = {e.id for e in g.evidence}
    assert all(set(x["evidence_ids"]) <= ev_ids for x in g.timeline)
    assert g.telemetry is not None and g.provenance_hash


# ------------------------------------------------------------------ pure helpers

def test_timestamps_receipts_and_intents():
    ex = Extraction(kind="voice", prompt_version="x", model="m", source_sha256="0",
                    segments=[XSegment(t_start=50.0, t_end=58.0, text="a"), XSegment(t_start=1.05, t_end=1.12, text="b")])
    normalize_times(ex, 120.0)
    assert ex.segments[1].t_start == 65.0 and ex.segments[1].t_end == 72.0  # 1.05 = 1:05
    assert parse_receipt_note("RECEIVED 5 - ONE SHORT") == {"received": 5, "short": 1}
    assert parse_receipt_note("rec'd 2 of 2, no damage")["received"] == 2
    assert classify_action("send it back on an RMA", "other", False) == "cancel"
    assert classify_action("not shipping it back", "cancel", False) == "approve"
    assert classify_action("it stays where it is on the drawing", "hold", False) == "keep_as_drawn"


# ------------------------------------------------------------------ generalization fixes (held-out lessons)

def test_multiblock_tag_grammar_and_spelled_spans():
    from strata.extract.textparse import TAG_STRICT_RE
    from strata.resolve.text import spelled_tag_spans
    assert [m.group(1) for m in TAG_STRICT_RE.finditer("FLOW-R-MAX unit TAG QRX-M2-05")] == ["QRX-M2-05"]
    spans = spelled_tag_spans("we moved Q R X, M two, oh five today", {"QRXM205"})
    assert spans and spans[0][1] == "QRXM205"


def test_ordinal_breaks_a_lookalike_tie(proj):
    profs = proj.ingestor.equip_profiles(proj.now)
    r = resolve(Mention(text="the second Acme unit", room_prior="B1-PUMP-11"), profs)
    assert r.outcome == "tentative" and r.entity_id == "eq:PMP-2"


def test_no_shipment_verdict_without_read_quantities(proj):
    cap(proj, "s9.jpg", "slip", 0, {"document": {"po_number": fval("PO-9")}, "items": [{"line_ref": fval("1")}]}, hint="B1-GATE")
    assert not any(c in ("SHORT_SHIPMENT", "OVER_SHIPMENT") for c, _ in codes(proj))


def test_extra_slip_line_is_unmatched_not_absorbed(proj):
    hdr = [{"text": "LN", "confidence": 1, "loc": {"bbox": [0.1, 0.30, 0.15, 0.32]}},
           {"text": "DESCRIPTION", "confidence": 1, "loc": {"bbox": [0.2, 0.30, 0.3, 0.32]}},
           {"text": "SHIPPED", "confidence": 1, "loc": {"bbox": [0.7, 0.30, 0.78, 0.32]}}]
    row = lambda y, n, d, q: [{"text": n, "confidence": .95, "loc": {"bbox": [0.11, y, 0.13, y + .02]}},
                              {"text": d, "confidence": .95, "loc": {"bbox": [0.2, y, 0.5, y + .02]}},
                              {"text": q, "confidence": .95, "loc": {"bbox": [0.73, y, 0.75, y + .02]}}]
    cap(proj, "s8.jpg", "slip", 0, {"document": {"po_number": fval("PO-8")}, "items": [],
                                     "texts": hdr + row(0.35, "1", "Inline fan BX-90", "5") + row(0.40, "2", "Spare filter rack kit", "1")},
        hint="B1-GATE")
    got = codes(proj)
    assert ("UNMATCHED_ITEM", None) in got and not any(c == "OVER_SHIPMENT" for c, _ in got)


def test_damage_on_installed_unit_in_its_own_yard_is_not_arrival_damage(proj):
    cap(proj, "g1.jpg", "photo", 0, {"items": [item("GNR-Q1-09", damage=fval("rust on base"))]}, hint="B1-YARD")
    assert not any(c == "DAMAGED_ON_ARRIVAL" for c, _ in codes(proj))


def test_move_between_same_kind_places_is_a_relocation(proj):
    cap(proj, "v9.wav", "voice", 0, {"segments": [{"t_start": 0, "t_end": 3, "text": "GNR-Q1-09 goes in the service yard east instead.", "confidence": .9}],
        "decisions": [{"action": "move", "quote": "GNR-Q1-09 goes in the service yard east instead", "subject_mentions": ["GNR-Q1-09"],
                       "to_location": "service yard east", "confidence": .9, "loc": {"t_start": 0, "t_end": 3}}]})
    cap(proj, "g2.jpg", "photo", 30, {"items": [item("GNR-Q1-09")]}, hint="B1-YARD2")
    assert ("DECISION_NOT_IN_SYSTEM", "GNR-Q1-09") in codes(proj)


def test_invalid_model_json_is_repaired_not_dropped():
    from strata.extract.models import WImage
    from strata.extract.providers import parse_lenient, repair_json_text
    fenced = '```json\n{"texts": [{"text": "ROOM 7", "confidence": 0.9}]}\n```\nHope this helps!'
    assert parse_lenient(WImage, fenced).texts[0].text == "ROOM 7"
    truncated = '{"items": [{"tag": {"value": "QQ-11", "confidence": 0.9}}, {"tag": {"value": "QQ-1'
    got = parse_lenient(WImage, truncated)
    assert [i.tag.value for i in got.items] == ["QQ-11"]  # the cut-off element is dropped, never half-kept
    bad_entry = '{"texts": [{"text": "OK", "confidence": 0.5}, {"confidence": 0.4}]}'  # second lacks required text
    assert [t.text for t in parse_lenient(WImage, bad_entry).texts] == ["OK"]
    assert repair_json_text("no json here") == "{}"


def test_verifier_repair_hands_off_only_when_load_bearing():
    from strata.ask import load_bearing
    assert not load_bearing([], "QQ-11 is in room 7.", ["QQ-11"])
    assert not load_bearing(["It was painted blue on 3 June."], "QQ-11 is in room 7.", ["QQ-11"])  # side remark
    assert load_bearing(["QQ-11 is in room 9."], "The crew is on site.", ["QQ-11"])  # the answer itself was dropped
    assert load_bearing(["Something."], "", [])


def test_type_word_with_number_is_an_ordinal(proj):
    profs = proj.ingestor.equip_profiles(proj.now)
    r = resolve(Mention(text="pump 2"), profs)
    assert r.entity_id == "eq:PMP-2" and r.outcome == "tentative"
    assert resolve(Mention(text="pump 7"), profs).entity_id is None  # out of range: never guessed


def test_type_only_reference_asks_which_one_and_room_text_resolves(proj):
    e = proj.where_is("the pump")
    assert e.status.value == "needs_human" and {c.entity.tag for c in e.findings[0].candidates} >= {"PMP-1", "PMP-2"}
    r = proj.resolve_reference("a pump")
    assert r.needs_human and len(r.entities) >= 2
    g = proj.graph_context(room_id="pump bay 11")  # free text, not the id
    assert g.status.value == "ok" and any(e.id == "room:B1-PUMP-11" for e in g.entities)
