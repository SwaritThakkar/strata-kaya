from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path

from strata.extract.models import Extraction, Loc, XField, XItem, XText
from strata.ingest.observed import CaptureIngestor
from strata.resolve.entity import EquipProfile, Mention, resolve, tag_score
from strata.resolve.text import fold
from strata.schema import Layer, Node, NodeType
from strata.service import Strata


MINI = Path(__file__).parent / "fixtures" / "mini"


def test_replay_is_idempotent_and_timeline_has_sim_time(tmp_path):
    service = Strata(MINI, db_path=tmp_path / "graph.db", provider="stub")
    try:
        first = service.replay()
        n = len(first.timeline or [])
        assert n == 8
        assert all("sim_time" in row for row in service.timeline())
        total_changes = len(service.timeline())
        again = service.replay()
        assert not (again.timeline or [])
        assert len(service.timeline()) == total_changes
        changes = service.get_changes(limit=1)
        assert changes.cursor is not None
        assert service.get_changes(cursor=changes.cursor).cursor is not None
    finally:
        service.close()


def test_absolute_upload_path_and_evidence_lookup(tmp_path):
    service = Strata(MINI, db_path=tmp_path / "graph.db", provider="stub")
    upload_dir = tmp_path / "captures" / "uploads"
    upload_dir.mkdir(parents=True)
    uploaded = upload_dir / "unlisted.jpg"
    shutil.copyfile(MINI / "captures" / "c02_yard.jpg", uploaded)
    try:
        result = service.ingest_capture(
            str(uploaded), sim_time=datetime.fromisoformat("2027-01-08T09:00:00"),
            device_id="test-device", location_hint="YARD-N",
        )
        assert result.status.value == "ok"
        assert result.evidence
        ev = service.get_evidence(result.evidence[0].id)
        assert ev.source == str(uploaded)
        assert service.evidence_file(ev.id) == uploaded
        replay_again = service.ingest_capture(str(uploaded))
        assert "already ingested" in replay_again.summary
    finally:
        service.close()


def test_exact_tag_in_recognized_text_is_linked_to_single_item(tmp_path):
    service = Strata(MINI, db_path=tmp_path / "graph.db", provider="stub")
    try:
        service.load_planned()
        profiles = service._equip_profiles(service.now)
        item = XItem(loc=Loc(bbox=[0.1, 0.1, 0.9, 0.9]))
        ex = Extraction(kind="photo", prompt_version="test", model="test", source_sha256="0" * 64,
                        items=[item], texts=[XText(text="TAG: CH-4B", role="label", confidence=0.99,
                                                   loc=Loc(bbox=[0.2, 0.2, 0.3, 0.24]))])
        CaptureIngestor._promote_visible_tags(ex.items, ex, profiles)
        assert ex.items[0].tag is not None
        assert ex.items[0].tag.value == "CH-4B"
        assert ex.items[0].tag.loc.bbox == [0.2, 0.2, 0.3, 0.24]
    finally:
        service.close()


def test_exact_tag_beats_soft_similarity_between_identical_equipment(tmp_path):
    alpha = MINI.parents[2] / "data" / "projects" / "alpha"
    service = Strata(alpha, db_path=tmp_path / "graph.db", provider="stub")
    try:
        service.load_planned()
        result = resolve(Mention(tag="GEN-01"), service._equip_profiles(service.now))
        assert result.outcome == "link"
        assert result.top.entity.tag == "GEN-01"
    finally:
        service.close()


def test_ocr_confusable_tags_are_ranked_without_guessing():
    cases = [("EQ-0A", "EQ-OA"), ("EQ-1A", "EQ-IA"), ("EQ-8B", "EQ-BB"), ("EQ-5A", "EQ-SA")]
    for index, (exact, observed) in enumerate(cases):
        node = Node(id=f"eq:test-{index}", type=NodeType.equipment, layer=Layer.planned, label=exact,
                    props={"tag": exact}, recorded_at=datetime.now(timezone.utc))
        target = EquipProfile.from_node(node)
        score, _ = tag_score(observed, target)
        assert score == 0.93
        assert fold(observed) == target.tag_fold


def test_equivalent_soft_matches_remain_ambiguous(tmp_path):
    alpha = MINI.parents[2] / "data" / "projects" / "alpha"
    service = Strata(alpha, db_path=tmp_path / "graph.db", provider="stub")
    try:
        service.load_planned()
        result = resolve(Mention(manufacturer="Caterpillar", model="3516C", equipment_type="generator"),
                         service._equip_profiles(service.now))
        assert result.outcome == "ambiguous"
        assert {c.entity.tag for c in result.candidates[:3]} >= {"GEN-01", "GEN-02", "GEN-03"}
    finally:
        service.close()


def test_as_of_excludes_later_observations(tmp_path):
    service = Strata(MINI, db_path=tmp_path / "graph.db", provider="stub")
    try:
        service.replay()
        before = datetime.fromisoformat("2027-01-04T08:00:00")
        after = datetime.fromisoformat("2027-01-06T12:00:00")
        assert service.store.nodes(as_of=before, type=NodeType.observation) == []
        assert service.store.nodes(as_of=after, type=NodeType.observation)
    finally:
        service.close()
