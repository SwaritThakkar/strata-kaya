"""Download the real Wikimedia Commons photos used as capture backgrounds.

Writes data/sources/commons/<key>.jpg and data/sources/commons/sources.json (title, author,
license, URL). Re-running is idempotent. Only CC BY / CC BY-SA / CC0 / public-domain files.

    uv run --group data python scripts/data/fetch_photos.py [--sheet]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from commons import fetch  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "sources" / "commons"

PHOTOS: dict[str, str] = {
    "chiller_york": "File:Chiller.jpg",
    "chiller_brisbane": "File:Chiller in a large commercial building, Brisbane.jpg",
    "chillers_rochester": "File:Chillers in a district cooling.jpg",
    "chiller_haer": 'File:FIRST FLOOR BLDG. 45, "TRANE CENTRAVAC" LOOKING EAST. - Fafnir Bearing Plant, Bounded on North side by Myrtle Street, on South side by Orange Street, on East side by Booth Street, and on West side by Grove Street, New Britain, Hartford County, CT HAER CONN,2-NEBRI,9-38.tif',
    "gen_dc": "File:Data center backup generators.jpg",
    "gen_hospital": "File:Power generator of a hospital data center.jpg",
    "gen_cat": "File:Cat Emergency Gen-Set.jpg",
    "gen_bank": "File:Una batteria di grossi generatori alimentati a gasolio in un Data Center in via di ultimazione.jpg",
    "tx_baltimore": "File:Pad mount substation in Baltimore County, MD.jpg",
    "tx_2024": "File:Pad-mounted Transformer Photo 2024.jpg",
    "tx_vermont": "File:Pad-mounted electrical transformer.jpg",
    "swgr": "File:Electrical switchgear.JPG",
    "ups_mge": "File:MGE Uninterruptible Power Supply at NERSC.jpg",
    "ups_room": "File:UPS units in the main server room - IMG 0148.jpg",
    "batt": "File:EPS 6000 Battery Cabinet.jpg",
    "crah": "File:DHL Netherlands local site computer room air conditioning unit and ductwork - IMG 3295.jpg",
    "datahall": "File:DHL Netherlands local site computer room server racks (2) - IMG 3299.jpg",
    "pdu": "File:UPS PDU Power Mgmt Module.jpg",
    "ats": "File:Generator Transfer Switch Full.jpg",
    "busway": "File:Sample busbar trunking system.jpg",
    "cabtray": "File:Cabtray 19.jpg",
    "warehouse": "File:Warehouse md17.jpg",
    "warehouse2": "File:Pallets for Gustav.jpg",
    "laydown": "File:Storage site - geograph.org.uk - 5944614.jpg",
    "laydown2": "File:Construction Storage Site in Cape Town CBD.jpg",
    "dock": "File:Modern loading dock.jpg",
    "pumps": "File:Trane AquaStream 3G chiller (8c).jpg",
    "chiller_capitol": "File:Capitol Power Plant Chiller (16654642165).jpg",
    "chiller_bgsu": "File:Chiller Plant Interior.jpg",
    "pump_pueblo": "File:Pueblo Chemical Agent-Destruction Pilot Plant Chiller Pump (8747363729).jpg",
    "pump_pueblo2": "File:Pueblo Chemical Agent-Destruction Pilot Plant Chiller Pump (9606585657).jpg",
    "ahu_p199": "File:Air handling unit.JPG",
    "ahu_beem": "File:HVAC Air Handler Unit, pic1.JPG",
    "ahu_brisbane": "File:Air handling units in large commercial building, Brisbane.jpg",
    "hall_bluewaters": "File:Raised floors in Blue Waters computing facility (1).jpg",
    "hall_bluewaters2": "File:Raised floors in Blue Waters computing facility (2).jpg",
    "hall_cern": "File:CERN Server 03.jpg",
    "gen_cummins": "File:Cummins Generator.jpg",
    "gen_cummins2": "File:Cummins generator.jpg",
    # bravo
    "ats_cummins": "File:Cummins Onan Transfer Switch Model No. OTPCB-4494345.JPG",
    "rtu_roof": "File:Rooftop Packaged Units.JPG",
    "dock2": "File:Warehouse Loading Dock.JPG",
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    reg_path = OUT / "sources.json"
    reg = json.loads(reg_path.read_text()) if reg_path.exists() else {}
    keys = [a for a in sys.argv[1:] if not a.startswith("--")] or list(PHOTOS)
    for key in keys:
        title = PHOTOS[key]
        try:
            meta = fetch(title, OUT / f"{key}.jpg", width=1600)
        except Exception as e:  # noqa: BLE001
            print(f"SKIP {key}: {e}")
            continue
        reg[key] = {k: meta[k] for k in ("title", "page_url", "author", "license", "license_url", "description")}
        print(f"ok  {key:<18} {meta['license']:<14} {meta['author'][:40]}")
    reg_path.write_text(json.dumps(reg, indent=1, ensure_ascii=False))

    if "--sheet" in sys.argv:
        from PIL import Image, ImageDraw
        files = sorted(OUT.glob("*.jpg"), key=lambda f: f.stat().st_mtime)[-int(next((a[8:] for a in sys.argv if a.startswith("--sheetn")), "99")):]
        cols, w, h = 6, 300, 225
        sheet = Image.new("RGB", (cols * w, ((len(files) + cols - 1) // cols) * (h + 18)), "white")
        d = ImageDraw.Draw(sheet)
        for i, f in enumerate(files):
            im = Image.open(f).convert("RGB")
            im.thumbnail((w, h))
            x, y = (i % cols) * w, (i // cols) * (h + 18)
            sheet.paste(im, (x, y))
            d.text((x + 4, y + h + 2), f.stem, fill="black")
        sheet.save(OUT.parent / "contact_sheet.jpg", quality=80)


if __name__ == "__main__":
    main()
