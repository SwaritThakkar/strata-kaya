# SOURCES: St. Brendan RMC - Central Utility Plant Expansion

Provenance and license of every real-world asset in this bundle, and how the synthetic parts were made. Everything is rebuilt by `scripts/data/` (see `scripts/data/README` in the docstrings): `build_planned.py bravo` then `render_media.py bravo`.

## 1. Fictional project

The project, owner, general contractor, site address (`1800 Wexford Prairie Drive, Larch Falls, MN 55999 (fictional)`), tags, PO numbers, submittal ids, schedule, deliveries, serial numbers and people/roles are **fictional**. Roles are synthetic ids. No real person is recorded.

## 2. Real equipment (manufacturer and model values)

Each value was checked against the manufacturer's public product page or datasheet on 2026-12-05. `model` means the exact model or catalogue number was verified. `family` means only the product family name is used, because an exact orderable model string could not be verified. Attribute values sit inside the published ranges. Vendors on POs are the manufacturers' own US sales entities, not invented distributors.

| Manufacturer | Model value used | Tags | Verified as | What the source says / what we use | Source |
|---|---|---|---|---|---|
| Carrier | AquaEdge 19DV | CHLR-B1-01, CHLR-B1-02 | family | AquaEdge 19DV water-cooled centrifugal: 350-1,150 tons, R-1233zd(E) (North America). We use 650 tons, the most common size by sales per Carrier's EPD (https://info.nsf.org/Certified/Sustain/ProdCert/EPD11017.pdf). | <https://www.carrier.com/us/en/commercial/chillers/19dv/technical-specifications/> |
| Armstrong | Design Envelope 4300 vertical in-line | PMP-B1-01, PMP-B1-02, PMP-B1-03, PMP-B1-04 | family | Design Envelope 4300 vertical in-line pumps: 25-25,000 USgpm, 10-300 ft head. We use 1300 gpm at 85 ft. | <https://armstrongfluidtechnology.com/products/design-envelope-4300-pumps> |
| Cummins | C1000 D6 series diesel generator set | EPG-L1-01, EPG-L1-02 | family | Cummins 1000 kW 60 Hz diesel gensets (D6 = 60 Hz family): spec sheet S-6786 (C1000D6ED) lists 1000 kWe / 1250 kVA emergency standby; the C1000D6RE page lists 1000 kW / 1250 kVA standby. The exact orderable model is not fixed here, so only the family name is used. The EPG-L1-02 nameplate deliberately shows a 400/230 V 50 Hz rating, the planted mismatch. | <https://www.cummins.com/sites/default/files/2025-06/s-6786-spec-sheet.pdf> |
| Cummins | OTPC transfer switch | ATS-LS-1, ATS-CR-1, ATS-EQ-1 | family | Cummins OTPC: 40-4000 A, open / closed / programmed transition, 3- or 4-pole, UL listed (spec sheet S-1270). We use 600 / 800 / 1200 A, 4-pole, 480 V. | <https://cummins.com/generators/transfer-switches> |
| Daikin Applied | Skyline outdoor air handler | AHU-R1-01, AHU-R1-02, AHU-R1-03 | family | Daikin Skyline outdoor air handler: 900-51,000 cfm (ASP 31-152, Feb 2026). We use 18,000 cfm. | <https://tahoeweb.daikinapplied.com/api/general/DownloadDocumentByName/media/ASP31-152 Vision and Skyline Air Handler (pub 2-2-26).pdf> |

## 3. Real photos (Wikimedia Commons)

Downloaded through the Commons API (`scripts/data/fetch_photos.py`) with a descriptive user agent. Only CC BY, CC BY-SA, CC0 and public-domain files were accepted. Scaled copies are kept in `data/sources/commons/`. Each capture is a **derivative**: cropped, perspective-warped, re-lit, noised, JPEG-recompressed, with synthetic labels composited on. Derivatives of CC BY-SA photos are shared under the same CC BY-SA license as their source. Photos were chosen to contain no people. Two candidates that showed people (`cabtray`, `warehouse2`) were downloaded during selection and are **not used** in any capture. Visible third-party brand marks in a background (for example a York or MGE logo) belong to that photo and are not claims about the project's equipment.

| Key | Used in | Title | Author | License | Source |
|---|---|---|---|---|---|
| `ats_cummins` | cap_b06 | File:Cummins Onan Transfer Switch Model No. OTPCB-4494345.JPG | StcudorPrewoP | CC BY-SA 3.0 | <https://commons.wikimedia.org/wiki/File:Cummins_Onan_Transfer_Switch_Model_No._OTPCB-4494345.JPG> |
| `chiller_brisbane` | cap_b02, cap_b12 | File:Chiller in a large commercial building, Brisbane.jpg | Kgbo | CC BY-SA 4.0 | <https://commons.wikimedia.org/wiki/File:Chiller_in_a_large_commercial_building,_Brisbane.jpg> |
| `dock2` | cap_b03 | File:Warehouse Loading Dock.JPG | Jandrinov at English Wikipedia | Public domain | <https://commons.wikimedia.org/wiki/File:Warehouse_Loading_Dock.JPG> |
| `gen_hospital` | cap_b05 | File:Power generator of a hospital data center.jpg | Mikael Häggström | CC0 | <https://commons.wikimedia.org/wiki/File:Power_generator_of_a_hospital_data_center.jpg> |
| `pumps` | cap_b10 | File:Trane AquaStream 3G chiller (8c).jpg | Cjp24 | CC BY-SA 4.0 | <https://commons.wikimedia.org/wiki/File:Trane_AquaStream_3G_chiller_(8c).jpg> |
| `rtu_roof` | cap_b08, cap_b09 | File:Rooftop Packaged Units.JPG | P199 | Public domain | <https://commons.wikimedia.org/wiki/File:Rooftop_Packaged_Units.JPG> |

## 4. Synthetic parts and how they were made

- **Nameplates, asset tags, crate stencils, door-tag signs, OS&D hold tags** are drawn with PIL (`render_media.py`) and composited onto the real photos. Each gets a perspective warp, slight blur, sensor noise, a glare blob (heavy on purpose for cap_025 "CH-48" and cap_028 "PDU-2?") and JPEG artifacts. All text on them is fictional project data.
- **Packing slips, bills of lading, delivery tickets, the whiteboard and the handwritten transfer note** are rendered as documents with PIL (system fonts Helvetica, Menlo, Noteworthy, Marker Felt and Bradley Hand). They are then "photographed": perspective, paper crumple shading, uneven light, a shadow band, and partial glare or occlusion.
- **Voice notes and the meeting** use macOS `say` with several built-in voices (one per synthetic role), converted with ffmpeg to 16 kHz mono WAV. The meeting is stitched per turn with natural pauses, fillers, nicknames and a reversal. Transcripts with timings are in `truth/` only.
- **The site-walk video** is a set of Ken-Burns pans over capture-style frames built from the real photos, stitched with ffmpeg, with `say` narration aligned per segment. Segment timings go to `truth/video_segments_<capture>.json`, never into `captures/`.
- **Drawings** (`planned/drawings/*.svg`, plus PDF exports through rsvg-convert) are generated floor plans: column grid, room polygons (`id` = svg_element_id, `data-room`), doors, equipment symbols (`data-tag`), north arrow and title block.
