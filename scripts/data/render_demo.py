"""Render the stage demo captures and the print props (B3). Not part of any eval manifest.

    uv run --group data python scripts/data/render_demo.py

Writes data/projects/alpha/captures/demo/IMG_FIX_CRAH10103.jpg (CRAH-101-03 set in Data Hall 101: the proof photo
for the wrong-room fix, same nameplate as cap_029 plus the hall 101 door sign), captures/demo/manifest.jsonl, and
A5 300 dpi print props (nameplates and door signs) into captures/demo/props/.
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from render_media import ROOT, camera_finish, compose_photo, door_sign, nameplate, rng_for

DEMO = ROOT / "data" / "projects" / "alpha" / "captures" / "demo"
A5 = (2480, 1748)  # landscape, 300 dpi

FIX = {"bg": "ahu_beem", "crop": (0.30, 0.0, 1.0, 1.0),
       "nameplate": {"tag": "CRAH-101-03", "mfr": "VERTIV / LIEBERT",
                     "lines": ["MODEL CW114  DOWNFLOW", "S/N 2412-CW-60409", "460V 3PH 60HZ  FLA 31.0"],
                     "at": (0.35, 0.42), "w": 0.26},
       "signs": [{"text": "L1-DH-101", "sub": "DATA HALL 101", "at": (0.82, 0.12), "w": 0.16}]}
MANIFEST = [{"name": "fix_crah10103", "capture_id": "demo_fix_crah10103", "sim_time": "2027-03-09T16:00:00-05:00",
             "kind": "photo", "file": "captures/demo/IMG_FIX_CRAH10103.jpg", "device_id": "dev-phone-03",
             "location_hint": "L1-DH-101", "hint_source": "qr_door_tag",
             "note": "CRAH-101-03 re-set in Data Hall 101 (proof for the wrong-room fix)"}]
PLATES = {"CRAH-101-03": ("VERTIV / LIEBERT", FIX["nameplate"]["lines"]),
          "UPS-2B": ("SCHNEIDER ELECTRIC", ["GALAXY VX  1250 kW", "480 V 3PH 60 Hz", "S/N QD2311250081"])}
SIGNS = {"L1-DH-101": "DATA HALL 101", "L1-DH-102": "DATA HALL 102", "L2-UPS-202": "UPS ROOM B 202"}


def _a5(obj: Image.Image, out: Path) -> None:
    page = Image.new("RGB", A5, "white")
    s = min(A5[0] * 0.9 / obj.width, A5[1] * 0.9 / obj.height)
    obj = obj.resize((int(obj.width * s), int(obj.height * s)), Image.LANCZOS)
    page.paste(obj, ((A5[0] - obj.width) // 2, (A5[1] - obj.height) // 2), obj)
    out.parent.mkdir(parents=True, exist_ok=True)
    page.save(out, dpi=(300, 300))


def main() -> None:
    DEMO.mkdir(parents=True, exist_ok=True)
    rnd = rng_for("demo_fix_crah10103")
    camera_finish(compose_photo(FIX, rnd), rnd, DEMO / "IMG_FIX_CRAH10103.jpg")
    (DEMO / "manifest.jsonl").write_text("".join(json.dumps(m) + "\n" for m in MANIFEST))
    for tag, (mfr, lines) in PLATES.items():
        _a5(nameplate(tag, mfr, lines, rng_for(f"prop_{tag}")), DEMO / "props" / f"nameplate_{tag}.png")
    for rid, sub in SIGNS.items():
        _a5(door_sign(rid, sub), DEMO / "props" / f"room_{rid}.png")
    print(f"wrote {DEMO}")


if __name__ == "__main__":
    main()
