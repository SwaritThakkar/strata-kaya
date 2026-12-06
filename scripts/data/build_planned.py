"""Build the planned layer, drawings, manifest and answer keys for a project bundle.

    uv run --group data python scripts/data/build_planned.py alpha
    uv run --group data python scripts/data/build_planned.py bravo

Reads scripts/data/spec_<project>.py and writes data/projects/<project>/{project.json,
planned/*, captures/manifest.jsonl, truth/*}. Media files are produced by render_media.py.
"""

from __future__ import annotations

import csv
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))

# ------------------------------------------------------------------ geometry shared by all sheets
W, H = 1600, 1100
COLS = "ABCDEFGH"
X0, DX = 140, 150
Y0, DY = 120, 110
TB_X = 1290  # title block left edge


def gx(c: float | str) -> float:
    if isinstance(c, str):
        c = COLS.index(c)
    return X0 + DX * c


def gy(r: float) -> float:
    return Y0 + DY * (r - 1)


def span_rect(span) -> tuple[float, float, float, float]:
    c0, c1, r0, r1 = span
    return gx(c0), gy(r0), gx(c1), gy(r1)


# symbol sizes (w, h) per equipment type
SYM = {
    "chiller": (170, 64), "generator": (110, 48), "mv_switchgear": (200, 40), "transformer": (66, 66),
    "lv_switchboard": (100, 34), "ats": (46, 34), "crah": (34, 78), "pdu": (46, 46), "ups": (180, 44),
    "battery_cabinet": (150, 36), "pump": (38, 38), "boiler": (120, 60), "ahu": (150, 60),
    "cooling_tower": (110, 90), "medical_air": (90, 50), "vfd": (40, 30), "fuel_tank": (130, 44),
}

STYLE = """
    .paper{fill:var(--paper,#ffffff)}
    .frame{fill:none;stroke:var(--ink,#5f646b);stroke-width:2}
    .grid{stroke:var(--ink-faint,#b4b8be);stroke-width:1;stroke-dasharray:14 5 3 5;fill:none}
    .bubble{fill:var(--paper,#ffffff);stroke:var(--ink,#5f646b);stroke-width:1.5}
    .bubble-t{font:600 15px Helvetica,Arial,sans-serif;fill:var(--ink,#5f646b);text-anchor:middle;dominant-baseline:central}
    .room{fill:var(--room-fill,rgba(0,0,0,0));stroke:var(--ink,#5f646b);stroke-width:6;stroke-linejoin:miter}
    .room.yard,.room.laydown,.room.gate{stroke-width:2.5;stroke-dasharray:18 6}
    .room.warehouse{stroke-width:4}
    .ctx{fill:none;stroke:var(--ink-faint,#b4b8be);stroke-width:1.5;stroke-dasharray:6 4}
    .ctx-t{font:500 12px Helvetica,Arial,sans-serif;fill:var(--ink-faint,#9a9fa6);letter-spacing:2px;text-anchor:middle}
    .door-gap{fill:var(--paper,#ffffff);stroke:none}
    .door{fill:none;stroke:var(--ink,#5f646b);stroke-width:1.2}
    .rname{font:600 15px Helvetica,Arial,sans-serif;fill:var(--ink,#5f646b);text-anchor:middle;letter-spacing:1px}
    .rnum-box{fill:var(--paper,#ffffff);stroke:var(--ink,#5f646b);stroke-width:1.2}
    .rnum{font:600 12px Menlo,Consolas,monospace;fill:var(--ink,#5f646b);text-anchor:middle;dominant-baseline:central}
    .eq{fill:var(--equip-fill,rgba(0,0,0,0.03));stroke:var(--ink,#5f646b);stroke-width:1.6}
    .eq-d{fill:none;stroke:var(--ink,#5f646b);stroke-width:1}
    .eq-t{font:600 11px Menlo,Consolas,monospace;fill:var(--ink,#5f646b);text-anchor:middle;dominant-baseline:central}
    .bus{fill:none;stroke:var(--ink,#5f646b);stroke-width:7;stroke-linecap:square}
    .bus-i{fill:none;stroke:var(--paper,#ffffff);stroke-width:3;stroke-dasharray:10 6}
    .tb{fill:none;stroke:var(--ink,#5f646b);stroke-width:1.5}
    .tb-s{font:500 10px Helvetica,Arial,sans-serif;fill:var(--ink-faint,#8d9299);letter-spacing:1.5px}
    .tb-m{font:600 14px Helvetica,Arial,sans-serif;fill:var(--ink,#5f646b)}
    .tb-l{font:700 40px Helvetica,Arial,sans-serif;fill:var(--ink,#5f646b)}
    .tb-n{font:400 11px Helvetica,Arial,sans-serif;fill:var(--ink,#5f646b)}
    .na{fill:var(--ink,#5f646b)}
"""


def symbol(tag: str, etype: str, cx: float, cy: float) -> str:
    w, h = SYM.get(etype, (60, 40))
    x, y = cx - w / 2, cy - h / 2
    out = [f'<g id="eq-{escape(tag)}" class="equip" data-tag="{escape(tag)}" data-type="{etype}">']
    out.append(f'<rect class="eq" x="{x:.1f}" y="{y:.1f}" width="{w}" height="{h}" rx="2"/>')
    d = []
    if etype == "chiller":  # two barrels + compressor
        d += [f'<rect class="eq-d" x="{x+8:.1f}" y="{y+8:.1f}" width="{w-16}" height="{h/2-12:.1f}" rx="{h/4-6:.1f}"/>',
              f'<rect class="eq-d" x="{x+8:.1f}" y="{cy+4:.1f}" width="{w-16}" height="{h/2-12:.1f}" rx="{h/4-6:.1f}"/>',
              f'<circle class="eq-d" cx="{x+w-26:.1f}" cy="{cy:.1f}" r="11"/>']
    elif etype == "transformer":
        d += [f'<path class="eq-d" d="M{x:.1f},{y:.1f} L{x+w:.1f},{y+h:.1f} M{x+w:.1f},{y:.1f} L{x:.1f},{y+h:.1f}"/>']
    elif etype == "generator":
        d += [f'<line class="eq-d" x1="{x+w*0.68:.1f}" y1="{y:.1f}" x2="{x+w*0.68:.1f}" y2="{y+h:.1f}"/>',
              f'<circle class="eq-d" cx="{x+w*0.84:.1f}" cy="{cy:.1f}" r="{h*0.3:.1f}"/>']
    elif etype in ("mv_switchgear", "lv_switchboard", "ups", "battery_cabinet"):
        n = max(2, int(w // 34))
        for i in range(1, n):
            xx = x + w * i / n
            d.append(f'<line class="eq-d" x1="{xx:.1f}" y1="{y:.1f}" x2="{xx:.1f}" y2="{y+h:.1f}"/>')
    elif etype == "pump":
        d += [f'<circle class="eq-d" cx="{cx:.1f}" cy="{cy:.1f}" r="{w/2-5:.1f}"/>',
              f'<path class="eq-d" d="M{cx-8:.1f},{cy-6:.1f} L{cx+9:.1f},{cy:.1f} L{cx-8:.1f},{cy+6:.1f} Z"/>']
    elif etype == "crah":
        d += [f'<path class="eq-d" d="M{x:.1f},{y:.1f} L{x+w:.1f},{y+h/2:.1f} L{x:.1f},{y+h:.1f}"/>']
    elif etype == "pdu":
        d += [f'<rect class="eq-d" x="{x+6:.1f}" y="{y+6:.1f}" width="{w-12}" height="{h-12}"/>']
    elif etype == "ats":
        d += [f'<path class="eq-d" d="M{x+8:.1f},{y+h-8:.1f} L{x+w-8:.1f},{y+8:.1f}"/>']
    elif etype == "cooling_tower":
        d += [f'<circle class="eq-d" cx="{cx:.1f}" cy="{cy:.1f}" r="{min(w,h)/2-10:.1f}"/>']
    elif etype in ("boiler", "ahu", "fuel_tank", "medical_air"):
        d += [f'<rect class="eq-d" x="{x+6:.1f}" y="{y+6:.1f}" width="{w-12}" height="{h-12}" rx="{(h-12)/2 if etype=="fuel_tank" else 2:.1f}"/>']
    out += d
    ty = y + h + 11 if etype not in ("crah",) else cy
    tx = cx if etype != "crah" else x + w + 40
    out.append(f'<text class="eq-t" x="{tx:.1f}" y="{ty:.1f}">{escape(tag)}</text>')
    out.append("</g>")
    return "".join(out)


def door(rect, side: str, pos: float, width: float = 38) -> str:
    x0, y0, x1, y1 = rect
    if side in "NS":
        y = y0 if side == "N" else y1
        x = x0 + (x1 - x0) * pos
        gap = f'<rect class="door-gap" x="{x-width/2:.1f}" y="{y-4:.1f}" width="{width}" height="8"/>'
        s = 1 if side == "N" else -1  # swing into the room
        hx = x - width / 2
        leaf = f'<line class="door" x1="{hx:.1f}" y1="{y:.1f}" x2="{hx:.1f}" y2="{y+s*width:.1f}"/>'
        arc = f'<path class="door" d="M{hx:.1f},{y+s*width:.1f} A{width},{width} 0 0,{1 if s>0 else 0} {hx+width:.1f},{y:.1f}"/>'
    else:
        x = x0 if side == "W" else x1
        y = y0 + (y1 - y0) * pos
        gap = f'<rect class="door-gap" x="{x-4:.1f}" y="{y-width/2:.1f}" width="8" height="{width}"/>'
        s = 1 if side == "W" else -1
        hy = y - width / 2
        leaf = f'<line class="door" x1="{x:.1f}" y1="{hy:.1f}" x2="{x+s*width:.1f}" y2="{hy:.1f}"/>'
        arc = f'<path class="door" d="M{x+s*width:.1f},{hy:.1f} A{width},{width} 0 0,{0 if s>0 else 1} {x:.1f},{hy+width:.1f}"/>'
    return gap + leaf + arc


def room_number(room_id: str) -> str:
    return room_id


def sheet_svg(spec, level: dict) -> str:
    P = spec.PROJECT
    lid = level["id"]
    rooms = [r for r in spec.ROOMS if r[1] == lid]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
             f'data-sheet="{level["sheet"]}" data-level="{lid}" data-project="{P["id"]}">',
             f"<title>{escape(level['sheet'])} {escape(level['title'])}</title>",
             f"<style>{STYLE}</style>",
             f'<rect class="paper" x="0" y="0" width="{W}" height="{H}"/>',
             f'<rect class="frame" x="20" y="20" width="{W-40}" height="{H-40}"/>']
    # grid
    parts.append('<g id="grid">')
    for i, c in enumerate(COLS):
        x = gx(i)
        parts.append(f'<line class="grid" x1="{x}" y1="70" x2="{x}" y2="{gy(8)+30}"/>')
        parts.append(f'<circle class="bubble" cx="{x}" cy="52" r="17"/><text class="bubble-t" x="{x}" y="52">{c}</text>')
    for r in range(1, 9):
        y = gy(r)
        parts.append(f'<line class="grid" x1="78" y1="{y}" x2="{gx(7)+40}" y2="{y}"/>')
        parts.append(f'<circle class="bubble" cx="58" cy="{y}" r="17"/><text class="bubble-t" x="58" y="{y}">{r}</text>')
    parts.append("</g>")
    # context
    parts.append('<g id="context">')
    for (lv, label, span, style) in spec.CONTEXT:
        if lv != lid:
            continue
        x0, y0, x1, y1 = span_rect(span)
        parts.append(f'<rect class="ctx" x="{x0+6}" y="{y0+6}" width="{x1-x0-12}" height="{y1-y0-12}"/>')
        parts.append(f'<text class="ctx-t" x="{(x0+x1)/2}" y="{(y0+y1)/2+4}">{escape(label)}</text>')
        if style == "stair":
            for k in range(1, 8):
                xx = x0 + 10 + k * (x1 - x0 - 20) / 8
                parts.append(f'<line class="ctx" x1="{xx:.1f}" y1="{y0+12}" x2="{xx:.1f}" y2="{y1-12}"/>')
    parts.append("</g>")
    # rooms
    parts.append('<g id="rooms">')
    for (rid, _lv, name, kind, span) in rooms:
        x0, y0, x1, y1 = span_rect(span)
        pts = f"{x0},{y0} {x1},{y0} {x1},{y1} {x0},{y1}"
        parts.append(f'<polygon id="rm-{rid}" class="room {kind}" data-room="{rid}" data-kind="{kind}" points="{pts}"/>')
    for (rid, side, pos) in spec.DOORS:
        r = next((r for r in rooms if r[0] == rid), None)
        if r:
            parts.append(door(span_rect(r[4]), side, pos))
    parts.append("</g>")
    # equipment
    parts.append('<g id="equipment">')
    eq_rooms = {e[0]: e for e in spec.EQUIPMENT}
    for tag, base, room, pos, *_ in spec.EQUIPMENT:
        if not any(r[0] == room for r in rooms):
            continue
        if pos is None and tag in getattr(spec, "BUSWAY_PATHS", {}):
            pts = " ".join(f"{gx(c):.1f},{gy(r):.1f}" for c, r in spec.BUSWAY_PATHS[tag])
            (lc, lr) = spec.BUSWAY_PATHS[tag][1]
            parts.append(f'<g id="eq-{tag}" class="equip" data-tag="{tag}" data-type="busway">'
                         f'<polyline class="bus" points="{pts}"/><polyline class="bus-i" points="{pts}"/>'
                         f'<text class="eq-t" x="{gx(lc)-70:.1f}" y="{gy(lr)-14:.1f}">{tag}</text></g>')
            continue
        parts.append(symbol(tag, base["type"], gx(pos[0]), gy(pos[1])))
    parts.append("</g>")
    # room labels (above equipment)
    parts.append('<g id="labels">')
    for (rid, _lv, name, kind, span) in rooms:
        x0, y0, x1, y1 = span_rect(span)
        cx = (x0 + x1) / 2
        ly = y1 - 44
        nm = name.upper()
        parts.append(f'<text class="rname" x="{cx}" y="{ly}">{escape(nm)}</text>')
        bw = 9 + 7.6 * len(rid)
        parts.append(f'<rect class="rnum-box" x="{cx-bw/2:.1f}" y="{ly+8}" width="{bw:.1f}" height="20" rx="10"/>'
                     f'<text class="rnum" x="{cx}" y="{ly+18}">{rid}</text>')
    parts.append("</g>")
    # scale bar + north arrow + title block
    sbx, sby = 140, gy(8) + 70
    parts.append('<g id="scale">')
    for k in range(4):
        parts.append(f'<rect x="{sbx+k*60}" y="{sby}" width="60" height="8" class="{"na" if k%2==0 else "tb"}"/>')
    parts.append(f'<text class="tb-n" x="{sbx}" y="{sby+24}">0</text><text class="tb-n" x="{sbx+120}" y="{sby+24}">30</text>'
                 f'<text class="tb-n" x="{sbx+232}" y="{sby+24}">60 FT</text>'
                 f'<text class="tb-s" x="{sbx+300}" y="{sby+8}">SCALE 1/16" = 1\'-0" (GRID BAYS 30\'-0")</text></g>')
    tb = [f'<g id="titleblock"><rect class="tb" x="{TB_X}" y="20" width="{W-20-TB_X}" height="{H-40}"/>']
    nx, ny = TB_X + 145, 110
    tb.append(f'<circle class="tb" cx="{nx}" cy="{ny}" r="38"/><path class="na" d="M{nx},{ny-34} L{nx+14},{ny+20} L{nx},{ny+10} L{nx-14},{ny+20} Z"/>'
              f'<text class="tb-m" x="{nx}" y="{ny-46}" text-anchor="middle">N</text>')
    y = 200
    def row(label, value, cls="tb-m", dy=46):
        nonlocal y
        tb.append(f'<line class="tb" x1="{TB_X}" y1="{y-22}" x2="{W-20}" y2="{y-22}"/>')
        tb.append(f'<text class="tb-s" x="{TB_X+14}" y="{y-6}">{escape(label)}</text>')
        lines = value if isinstance(value, list) else [value]
        for i, v in enumerate(lines):
            tb.append(f'<text class="{cls}" x="{TB_X+14}" y="{y+14+i*17}">{escape(v)}</text>')
        y += dy + 17 * (len(lines) - 1)
    row("PROJECT", [P["name"].split(" - ")[0].upper(), P["name"].split(" - ")[-1]])
    row("SITE", _wrap(P["site_address"], 34), "tb-n")
    row("OWNER", P.get("owner", ""), "tb-n")
    row("GENERAL CONTRACTOR", P.get("general_contractor", ""), "tb-n")
    row("SHEET TITLE", _wrap(level["title"], 26))
    row("LEVEL", f'{level["id"]}  -  {level["name"].split(" - ")[-1]}', "tb-n")
    row("SCALE", '1/16" = 1\'-0"', "tb-n")
    row("ISSUE", ["IFC REV 3   2027-02-15", "FICTIONAL PROJECT FOR DEMO USE"], "tb-n", 56)
    row("LEGEND", ["solid walls = enclosed room", "dashed = yard / laydown / gate", "tagged boxes = specified equipment"], "tb-n", 66)
    tb.append(f'<line class="tb" x1="{TB_X}" y1="{H-170}" x2="{W-20}" y2="{H-170}"/>')
    tb.append(f'<text class="tb-s" x="{TB_X+14}" y="{H-150}">SHEET</text>')
    tb.append(f'<text class="tb-l" x="{TB_X+14}" y="{H-90}">{escape(level["sheet"])}</text>')
    tb.append(f'<text class="tb-n" x="{TB_X+14}" y="{H-60}">{escape(P["id"].upper())} / {escape(level["id"])}</text>')
    tb.append("</g>")
    parts += tb
    parts.append("</svg>")
    return "\n".join(parts)


def _wrap(s: str, n: int) -> list[str]:
    words, lines, cur = s.split(), [], ""
    for w_ in words:
        if len(cur) + len(w_) + 1 > n and cur:
            lines.append(cur)
            cur = w_
        else:
            cur = (cur + " " + w_).strip()
    if cur:
        lines.append(cur)
    return lines


# ------------------------------------------------------------------ writers
def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def jdump(o) -> str:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def build(project: str) -> Path:
    spec = importlib.import_module(f"spec_{project}")
    out = ROOT / "data" / "projects" / project
    planned = out / "planned"
    (planned / "drawings").mkdir(parents=True, exist_ok=True)
    (out / "captures").mkdir(parents=True, exist_ok=True)
    (out / "truth").mkdir(parents=True, exist_ok=True)

    P = spec.PROJECT
    level_by_id = {lv["id"]: lv for lv in spec.LEVELS}
    pj = {k: P[k] for k in ("id", "name", "site_address", "timezone", "sim_start", "sim_end")}
    pj["levels"] = [{"id": lv["id"], "name": lv["name"], "drawing": f'planned/drawings/{lv["sheet"]}.svg'} for lv in spec.LEVELS]
    pj["fictional"] = True
    (out / "project.json").write_text(json.dumps(pj, indent=2, ensure_ascii=False) + "\n")

    rows = []
    for (rid, lv, name, kind, span) in spec.ROOMS:
        x0, y0, x1, y1 = span_rect(span)
        rows.append([rid, lv, name, kind, level_by_id[lv]["sheet"], f"rm-{rid}", round((x0 + x1) / 2, 1), round((y0 + y1) / 2, 1)])
    write_csv(planned / "rooms.csv", ["room_id", "level_id", "name", "kind", "drawing_sheet", "svg_element_id", "x", "y"], rows)

    rows = []
    for tag, base, room, _pos, po, line, act in spec.EQUIPMENT:
        sub = spec.SUBMITTALS[tag][0]
        rows.append([tag, base["type"], base["manufacturer"], base["model"], jdump(base["attributes"]), room, sub, po, line, act])
    write_csv(planned / "equipment.csv", ["tag", "type", "manufacturer", "model", "attributes_json", "room_id",
                                          "submittal_id", "po_number", "po_line", "activity_id"], rows)

    rows = [[po, ln, v, d, m, mo, q, u, ";".join(tags), req, st] for (po, ln, v, d, m, mo, q, u, tags, req, st) in spec.PO_LINES]
    write_csv(planned / "po_lines.csv", ["po_number", "line", "vendor", "description", "manufacturer", "model", "qty", "uom",
                                         "tags", "required_on_site", "status"], rows)

    base_by_tag = {e[0]: e[1] for e in spec.EQUIPMENT}
    rows = []
    for tag, (sid, rev, st, date) in spec.SUBMITTALS.items():
        attrs = dict(base_by_tag[tag]["attributes"])
        attrs["manufacturer"] = base_by_tag[tag]["manufacturer"]
        attrs["model"] = base_by_tag[tag]["model"]
        attrs.update(getattr(spec, "SUBMITTAL_NOTES", {}).get(tag, {}))
        rows.append([sid, tag, rev, st, date, jdump(attrs)])
    write_csv(planned / "submittals.csv", ["submittal_id", "tag", "rev", "status", "date", "attributes_json"], rows)

    rows = [[a, n, r, s, f, ";".join(p), st] for (a, n, r, s, f, p, st) in spec.SCHEDULE]
    write_csv(planned / "schedule.csv", ["activity_id", "name", "room_id", "start", "finish", "predecessors", "status"], rows)

    write_csv(planned / "deliveries.csv", ["delivery_id", "po_number", "expected_date", "gate", "status"],
              [list(d) for d in spec.DELIVERIES])

    if getattr(spec, "REFERENCE_LEAD_TIMES", None):
        write_csv(planned / "reference_lead_times.csv",
                  ["equipment_class", "metric", "value_low", "value_high", "unit", "as_of", "source_url", "note"],
                  [list(r) for r in spec.REFERENCE_LEAD_TIMES])

    for lv in spec.LEVELS:
        svg = sheet_svg(spec, lv)
        p = planned / "drawings" / f'{lv["sheet"]}.svg'
        p.write_text(svg)
        if shutil.which("rsvg-convert"):
            subprocess.run(["rsvg-convert", "-f", "pdf", "-o", str(p.with_suffix(".pdf")), str(p)], check=False)

    # manifest
    with (out / "captures" / "manifest.jsonl").open("w") as f:
        for c in sorted(spec.CAPTURES, key=lambda c: c["sim_time"]):
            f.write(jdump({k: c[k] for k in ("capture_id", "sim_time", "kind", "file", "device_id", "location_hint",
                                             "hint_source", "note")}) + "\n")

    # truth
    with (out / "truth" / "expected_findings.jsonl").open("w") as f:
        for c in spec.CAPTURES:
            for code, tag, room, notes in c["findings"]:
                f.write(jdump({"capture_id": c["capture_id"], "code": code, "subject_tag": tag,
                               "location_room_id": room, "notes": notes}) + "\n")
    with (out / "truth" / "expected_links.jsonl").open("w") as f:
        for c in spec.CAPTURES:
            for mention, tag in c["links"]:
                f.write(jdump({"capture_id": c["capture_id"], "mention": mention, "entity_tag": tag}) + "\n")
    with (out / "truth" / "expected_queries.jsonl").open("w") as f:
        for q in spec.QUERIES:
            f.write(jdump(q) + "\n")
    print(f"planned layer written: {out.relative_to(ROOT)}")
    return out


if __name__ == "__main__":
    for p in sys.argv[1:] or ["alpha"]:
        build(p)
