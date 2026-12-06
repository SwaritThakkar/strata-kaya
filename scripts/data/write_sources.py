"""Write data/projects/<id>/SOURCES.md: provenance of every real-world asset + how synthetic data was built.

    uv run --group data python scripts/data/write_sources.py alpha
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))

# Datasheet / product-page evidence for each manufacturer + model value used in the bundles.
# level: "model" = exact model / catalogue number verified; "family" = product family name only.
PRODUCT_SOURCES = {
    ("Trane", "CenTraVac CVHF"): ("family",
        "https://www.trane.com/commercial/north-america/us/en/products-systems/chillers/water-cooled-chillers/centrifugal-liquid-cooled-chillers.html",
        "Trane lists CVHF at 325-1,800 tons (some regional pages say 1,900), 2-stage compressor, R-514A. We use 1000 tons. The exact model string (e.g. CVHF1000) is not verified, so only the family name 'CenTraVac CVHF' is used."),
    ("Caterpillar", "3516C"): ("model",
        "https://www.cat.com/en_US/products/new/power-systems/electric-power/diesel-generator-sets/1000028912.html",
        "Cat 3516C (60 Hz) diesel generator set: 1650-2500 ekW, standby 2500 ekW / prime 2250 ekW at 1800 rpm (EPA Tier 2 listing). We use 2500 ekW standby."),
    ("ABB", "SafeGear"): ("family",
        "https://new.abb.com/medium-voltage/switchgear/air-insulated/ansi/ansi-air-insulated-primary-switchgear-safegear-safegear-hd",
        "ANSI arc-resistant metal-clad switchgear, 5 / 15 kV, up to 50 kA, main bus 1200-4000 A, ADVAC / AMVAC breakers. We use 15 kV, 2000 A, 40 kA."),
    ("Eaton", "Cooper Power series three-phase pad-mounted transformer"): ("family",
        "https://www.eaton.com/mx/en-us/catalog/medium-voltage-power-distribution-control-systems/three-phase-pad-mounted-transformer.html",
        "Eaton Cooper Power series three-phase pad-mount: about 45-10,000 kVA standard (VFI variant to 12,000 kVA), primary to 34.5 kV. Standard steps include 2500 and 3000 kVA (SMU design guide, https://www.smu.edu/-/media/site/businessfinance/facilitiesmanagementsustainability/design_guidelines2021/26---x---appendix-26-c---three-phase-pad-mounted-distribution-tra.pdf). We use 3000 kVA (TX-2 nameplate 2500 kVA is the planted mismatch). Envirotemp FR3 is Cargill's natural-ester fluid, used in Eaton Envirotran units."),
    ("Eaton", "Pow-R-Line Xpert"): ("family",
        "https://www.eaton.com/us/en-us/catalog/low-voltage-power-distribution-controls-systems/pow-R-line-X-general-purpose-distribution-switchboard.html",
        "Pow-R-Line Xpert general-purpose switchboard: 400-6000 A, 600 Vac max, 65 / 85 / 100 / 200 kAIC, UL 891. We use 4000 A, 480Y/277 V, 100 kAIC."),
    ("ASCO", "7000 Series bypass-isolation transfer switch"): ("family",
        "https://download.schneider-electric.com/doc/TS-BR-7000PTS/7000-SERIES-Low-Voltage_Pub-3040-R24.pdf",
        "ASCO 7000 Series power transfer switch: 30-4000 A, 115-600 V; bypass-isolation versions 150-4000 A. We use 3000 A, 4-pole, 480 V."),
    ("Vertiv", "Liebert CW CW114"): ("model",
        "https://www.vertiv.com/en-us/products-catalog/thermal-management/room-cooling/cw114-114kw/",
        "Liebert CW CW114: total about 132 kW, net sensible about 115 kW, 17,300 CFM, 1925 lb, upflow / downflow, EC plug fans. We use exactly these values."),
    ("Vertiv", "Liebert PPC"): ("family",
        "https://www.vertiv.com/en-us/products-catalog/critical-power/power-distribution/liebert-ppc-distribution-cabinet-new-large-ppc-400-750kva/",
        "Liebert PPC: 400 / 500 / 600 / 750 kVA standard, 480 V in, 208/120 V out; 500 kVA weighs 5842 lb (data sheet SL-71294). We use 500 kVA."),
    ("Schneider Electric", "Galaxy VX"): ("family",
        "https://www.se.com/ca/en/product-range/63732",
        "Galaxy VX: 500-1500 kW, 3-phase, 480 V models (500 / 625 / 750 / 800 / 1000 / 1100 / 1250 / 1500 kW in the 480 V tech spec 990-5451). We use 1250 kW, 480 V."),
    ("Schneider Electric", "Galaxy Lithium-ion Battery Cabinet UL (LIBSESMG17UL)"): ("model",
        "https://apc.com/us/en/product/LIBSESMG17UL/galaxy-lithiumion-battery-cabinet-ul-with-17-x-2-04-kwh-battery-modules",
        "Galaxy Lithium-ion Battery Cabinet UL with 17 x 2.04 kWh modules (Samsung SDI modules per Schneider FAQ000225346)."),
    ("Eaton", "Pow-R-Way III"): ("family",
        "https://www.eaton.com/content/dam/eaton/products/low-voltage-power-distribution-controls-systems/busway/resources/pow-r-way-iii-brochure-BR01701001E.pdf",
        "Pow-R-Way III busway: up to 5000 A Cu / 4000 A Al; the brochure's short-circuit table starts at 225 A. We use 2000 A Cu, 480 V."),
    ("Bell & Gossett", "Series e-1510"): ("family",
        "https://prod.xylem.com/siteassets/brand/bell-amp-gossett/resources/technical-brochure/series-e-1510x-smart-pump-technical-brochure-bge-1510xtb-4000014-r3.pdf",
        "Series e-1510 end-suction pump, 26 sizes; the e-1510X brochure lists up to 1600 GPM / 400 ft. We use 1500 GPM at 70-90 ft."),
    ("Carrier", "AquaEdge 19DV"): ("family",
        "https://www.carrier.com/us/en/commercial/chillers/19dv/technical-specifications/",
        "AquaEdge 19DV water-cooled centrifugal: 350-1,150 tons, R-1233zd(E) (North America). We use 650 tons, the most common size by sales per Carrier's EPD (https://info.nsf.org/Certified/Sustain/ProdCert/EPD11017.pdf)."),
    ("Armstrong", "Design Envelope 4300 vertical in-line"): ("family",
        "https://armstrongfluidtechnology.com/products/design-envelope-4300-pumps",
        "Design Envelope 4300 vertical in-line pumps: 25-25,000 USgpm, 10-300 ft head. We use 1300 gpm at 85 ft."),
    ("Cummins", "C1000 D6 series diesel generator set"): ("family",
        "https://www.cummins.com/sites/default/files/2025-06/s-6786-spec-sheet.pdf",
        "Cummins 1000 kW 60 Hz diesel gensets (D6 = 60 Hz family): spec sheet S-6786 (C1000D6ED) lists 1000 kWe / 1250 kVA emergency standby; the C1000D6RE page lists 1000 kW / 1250 kVA standby. The exact orderable model is not fixed here, so only the family name is used. The EPG-L1-02 nameplate deliberately shows a 400/230 V 50 Hz rating, the planted mismatch."),
    ("Cummins", "OTPC transfer switch"): ("family",
        "https://cummins.com/generators/transfer-switches",
        "Cummins OTPC: 40-4000 A, open / closed / programmed transition, 3- or 4-pole, UL listed (spec sheet S-1270). We use 600 / 800 / 1200 A, 4-pole, 480 V."),
    ("Daikin Applied", "Skyline outdoor air handler"): ("family",
        "https://tahoeweb.daikinapplied.com/api/general/DownloadDocumentByName/media/ASP31-152 Vision and Skyline Air Handler (pub 2-2-26).pdf",
        "Daikin Skyline outdoor air handler: 900-51,000 cfm (ASP 31-152, Feb 2026). We use 18,000 cfm."),
    ("ABB", "ACH580"): ("family",
        "https://new.abb.com/drives/low-voltage-ac/industry-specific-drives/ach580",
        "Real ABB HVAC drive family, used only for the deliberately UNMATCHED crate (VFD-CT-3) that is not in the project."),
}


def product_table(spec) -> list[str]:
    seen, rows = set(), []
    for tag, base, *_ in spec.EQUIPMENT:
        key = (base["manufacturer"], base["model"])
        if key in seen:
            continue
        seen.add(key)
        tags = [t for t, b, *_ in spec.EQUIPMENT if (b["manufacturer"], b["model"]) == key]
        lvl, url, note = PRODUCT_SOURCES[key]
        rows.append(f"| {key[0]} | {key[1]} | {', '.join(tags)} | {lvl} | {note} | <{url}> |")
    for key in getattr(spec, "EXTRA_PRODUCTS", []):
        lvl, url, note = PRODUCT_SOURCES[key]
        rows.append(f"| {key[0]} | {key[1]} | (not in project) | {lvl} | {note} | <{url}> |")
    return rows


def photo_usage(spec) -> dict[str, list[str]]:
    use: dict[str, list[str]] = {}
    for c in spec.CAPTURES:
        bg = c["make"].get("bg")
        if bg:
            use.setdefault(bg, []).append(c["capture_id"])
        if c["make"].get("script") == "video":
            for seg in spec.VIDEO:
                use.setdefault(seg[1], []).append(c["capture_id"] + " (video)")
    return use


def write(project: str) -> None:
    spec = importlib.import_module(f"spec_{project}")
    reg = json.loads((ROOT / "data/sources/commons/sources.json").read_text())
    use = photo_usage(spec)
    L = [f"# SOURCES: {spec.PROJECT['name']}", "",
         "Provenance and license of every real-world asset in this bundle, and how the synthetic parts were made. "
         "Everything is rebuilt by `scripts/data/` (see `scripts/data/README` in the docstrings): "
         f"`build_planned.py {project}` then `render_media.py {project}`.", "",
         "## 1. Fictional project",
         "",
         f"The project, owner, general contractor, site address (`{spec.PROJECT['site_address']}`), tags, PO numbers, submittal ids, "
         "schedule, deliveries, serial numbers and people/roles are **fictional**. Roles are synthetic ids. No real person is recorded.",
         "",
         "## 2. Real equipment (manufacturer and model values)",
         "",
         "Each value was checked against the manufacturer's public product page or datasheet on 2026-12-05. "
         "`model` means the exact model or catalogue number was verified. `family` means only the product family name is used, "
         "because an exact orderable model string could not be verified. Attribute values sit inside the published ranges. "
         "Vendors on POs are the manufacturers' own US sales entities, not invented distributors.",
         "",
         "| Manufacturer | Model value used | Tags | Verified as | What the source says / what we use | Source |",
         "|---|---|---|---|---|---|"]
    L += product_table(spec)
    if project == "alpha":
        L += ["", "### Reference statistic", "",
              "`planned/reference_lead_times.csv` cites Wood Mackenzie, *Supply shortages and an inflexible market give rise to high power "
              "transformer lead times* (B. Boucher, 2 Apr 2024): transformer lead times rose from about 50 weeks (2021) to 120 weeks on "
              "average (2024); large substation and GSU units take 80-210 weeks. "
              "<https://www.woodmac.com/news/opinion/supply-shortages-and-an-inflexible-market-give-rise-to-high-power-transformer-lead-times/>"]
    L += ["", "## 3. Real photos (Wikimedia Commons)", "",
          "Downloaded through the Commons API (`scripts/data/fetch_photos.py`) with a descriptive user agent. Only CC BY, CC BY-SA, CC0 "
          "and public-domain files were accepted. Scaled copies are kept in `data/sources/commons/`. Each capture is a **derivative**: "
          "cropped, perspective-warped, re-lit, noised, JPEG-recompressed, with synthetic labels composited on. Derivatives of CC BY-SA "
          "photos are shared under the same CC BY-SA license as their source. Photos were chosen to contain no people. Two candidates "
          "that showed people (`cabtray`, `warehouse2`) were downloaded during selection and are **not used** in any capture. "
          "Visible third-party brand marks in a background (for example a York or MGE logo) belong to that photo and are not claims about the "
          "project's equipment.", "",
          "| Key | Used in | Title | Author | License | Source |", "|---|---|---|---|---|---|"]
    for key in sorted(use):
        m = reg[key]
        title = m["title"].replace("|", "/")
        L.append(f"| `{key}` | {', '.join(sorted(set(use[key])))} | {title} | {m['author'][:60]} | {m['license']} | <{m['page_url']}> |")
    L += ["", "## 4. Synthetic parts and how they were made", "",
          "- **Nameplates, asset tags, crate stencils, door-tag signs, OS&D hold tags** are drawn with PIL (`render_media.py`) and "
          "composited onto the real photos. Each gets a perspective warp, slight blur, sensor noise, a glare blob (heavy on purpose for cap_025 "
          "\"CH-48\" and cap_028 \"PDU-2?\") and JPEG artifacts. All text on them is fictional project data.",
          "- **Packing slips, bills of lading, delivery tickets, the whiteboard and the handwritten transfer note** are rendered as documents with "
          "PIL (system fonts Helvetica, Menlo, Noteworthy, Marker Felt and Bradley Hand). They are then \"photographed\": perspective, paper "
          "crumple shading, uneven light, a shadow band, and partial glare or occlusion.",
          "- **Voice notes and the meeting** use macOS `say` with several built-in voices (one per synthetic role), converted with ffmpeg to "
          "16 kHz mono WAV. The meeting is stitched per turn with natural pauses, fillers, nicknames and a reversal. Transcripts with timings "
          "are in `truth/` only.",
          "- **The site-walk video** is a set of Ken-Burns pans over capture-style frames built from the real photos, stitched with ffmpeg, with "
          "`say` narration aligned per segment. Segment timings go to `truth/video_segments_<capture>.json`, never into `captures/`.",
          "- **Drawings** (`planned/drawings/*.svg`, plus PDF exports through rsvg-convert) are generated floor plans: column grid, room polygons "
          "(`id` = svg_element_id, `data-room`), doors, equipment symbols (`data-tag`), north arrow and title block.",
          ""]
    out = ROOT / "data/projects" / project / "SOURCES.md"
    out.write_text("\n".join(L))
    print("wrote", out.relative_to(ROOT))


if __name__ == "__main__":
    for p in sys.argv[1:] or ["alpha"]:
        write(p)
