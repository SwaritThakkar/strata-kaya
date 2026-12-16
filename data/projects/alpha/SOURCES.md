# SOURCES: Project Alpha - Hyperscale Data Center, Building 1

Provenance and license of every real-world asset in this bundle, and how the synthetic parts were made. Everything is rebuilt by `scripts/data/` (see `scripts/data/README` in the docstrings): `build_planned.py alpha` then `render_media.py alpha`.

## 1. Fictional project

The project, owner, general contractor, site address (`4100 Meridian Tech Parkway, Ashgrove Station, VA 20199 (fictional)`), tags, PO numbers, submittal ids, schedule, deliveries, serial numbers and people/roles are **fictional**. Roles are synthetic ids. No real person is recorded.

## 2. Real equipment (manufacturer and model values)

Each value was checked against the manufacturer's public product page or datasheet on 2026-12-05. `model` means the exact model or catalogue number was verified. `family` means only the product family name is used, because an exact orderable model string could not be verified. Attribute values sit inside the published ranges. Vendors on POs are the manufacturers' own US sales entities, not invented distributors.

| Manufacturer | Model value used | Tags | Verified as | What the source says / what we use | Source |
|---|---|---|---|---|---|
| Trane | CenTraVac CVHF | CH-4A, CH-4B, CH-4C | family | Trane lists CVHF at 325-1,800 tons (some regional pages say 1,900), 2-stage compressor, R-514A. We use 1000 tons. The exact model string (e.g. CVHF1000) is not verified, so only the family name 'CenTraVac CVHF' is used. | <https://www.trane.com/commercial/north-america/us/en/products-systems/chillers/water-cooled-chillers/centrifugal-liquid-cooled-chillers.html> |
| Caterpillar | 3516C | GEN-01, GEN-02, GEN-03 | model | Cat 3516C (60 Hz) diesel generator set: 1650-2500 ekW, standby 2500 ekW / prime 2250 ekW at 1800 rpm (EPA Tier 2 listing). We use 2500 ekW standby. | <https://www.cat.com/en_US/products/new/power-systems/electric-power/diesel-generator-sets/1000028912.html> |
| ABB | SafeGear | SWGR-MV-1 | family | ANSI arc-resistant metal-clad switchgear, 5 / 15 kV, up to 50 kA, main bus 1200-4000 A, ADVAC / AMVAC breakers. We use 15 kV, 2000 A, 40 kA. | <https://new.abb.com/medium-voltage/switchgear/air-insulated/ansi/ansi-air-insulated-primary-switchgear-safegear-safegear-hd> |
| Eaton | Cooper Power series three-phase pad-mounted transformer | TX-1, TX-2 | family | Eaton Cooper Power series three-phase pad-mount: about 45-10,000 kVA standard (VFI variant to 12,000 kVA), primary to 34.5 kV. Standard steps include 2500 and 3000 kVA (SMU design guide, https://www.smu.edu/-/media/site/businessfinance/facilitiesmanagementsustainability/design_guidelines2021/26---x---appendix-26-c---three-phase-pad-mounted-distribution-tra.pdf). We use 3000 kVA (TX-2 nameplate 2500 kVA is the planted mismatch). Envirotemp FR3 is Cargill's natural-ester fluid, used in Eaton Envirotran units. | <https://www.eaton.com/mx/en-us/catalog/medium-voltage-power-distribution-control-systems/three-phase-pad-mounted-transformer.html> |
| Eaton | Pow-R-Line Xpert | SWBD-1A, SWBD-1B | family | Pow-R-Line Xpert general-purpose switchboard: 400-6000 A, 600 Vac max, 65 / 85 / 100 / 200 kAIC, UL 891. We use 4000 A, 480Y/277 V, 100 kAIC. | <https://www.eaton.com/us/en-us/catalog/low-voltage-power-distribution-controls-systems/pow-R-line-X-general-purpose-distribution-switchboard.html> |
| ASCO | 7000 Series bypass-isolation transfer switch | ATS-1, ATS-2 | family | ASCO 7000 Series power transfer switch: 30-4000 A, 115-600 V; bypass-isolation versions 150-4000 A. We use 3000 A, 4-pole, 480 V. | <https://download.schneider-electric.com/doc/TS-BR-7000PTS/7000-SERIES-Low-Voltage_Pub-3040-R24.pdf> |
| Vertiv | Liebert CW CW114 | CRAH-101-01, CRAH-101-02, CRAH-101-03, CRAH-102-01, CRAH-102-02, CRAH-102-03 | model | Liebert CW CW114: total about 132 kW, net sensible about 115 kW, 17,300 CFM, 1925 lb, upflow / downflow, EC plug fans. We use exactly these values. | <https://www.vertiv.com/en-us/products-catalog/thermal-management/room-cooling/cw114-114kw/> |
| Vertiv | Liebert PPC | PDU-1A, PDU-1B, PDU-2A, PDU-2B | family | Liebert PPC: 400 / 500 / 600 / 750 kVA standard, 480 V in, 208/120 V out; 500 kVA weighs 5842 lb (data sheet SL-71294). We use 500 kVA. | <https://www.vertiv.com/en-us/products-catalog/critical-power/power-distribution/liebert-ppc-distribution-cabinet-new-large-ppc-400-750kva/> |
| Schneider Electric | Galaxy VX | UPS-2A, UPS-2B | family | Galaxy VX: 500-1500 kW, 3-phase, 480 V models (500 / 625 / 750 / 800 / 1000 / 1100 / 1250 / 1500 kW in the 480 V tech spec 990-5451). We use 1250 kW, 480 V. | <https://www.se.com/ca/en/product-range/63732> |
| Schneider Electric | Galaxy Lithium-ion Battery Cabinet UL (LIBSESMG17UL) | BATT-2A, BATT-2B | model | Galaxy Lithium-ion Battery Cabinet UL with 17 x 2.04 kWh modules (Samsung SDI modules per Schneider FAQ000225346). | <https://apc.com/us/en/product/LIBSESMG17UL/galaxy-lithiumion-battery-cabinet-ul-with-17-x-2-04-kwh-battery-modules> |
| Eaton | Pow-R-Way III | BUS-1A, BUS-1B | family | Pow-R-Way III busway: up to 5000 A Cu / 4000 A Al; the brochure's short-circuit table starts at 225 A. We use 2000 A Cu, 480 V. | <https://www.eaton.com/content/dam/eaton/products/low-voltage-power-distribution-controls-systems/busway/resources/pow-r-way-iii-brochure-BR01701001E.pdf> |
| Bell & Gossett | Series e-1510 | P-CHW-1, P-CHW-2, P-CW-1, P-CW-2 | family | Series e-1510 end-suction pump, 26 sizes; the e-1510X brochure lists up to 1600 GPM / 400 ft. We use 1500 GPM at 70-90 ft. | <https://prod.xylem.com/siteassets/brand/bell-amp-gossett/resources/technical-brochure/series-e-1510x-smart-pump-technical-brochure-bge-1510xtb-4000014-r3.pdf> |
| ABB | ACH580 | (not in project) | family | Real ABB HVAC drive family, used only for the deliberately UNMATCHED crate (VFD-CT-3) that is not in the project. | <https://new.abb.com/drives/low-voltage-ac/industry-specific-drives/ach580> |

### Reference statistic

`planned/reference_lead_times.csv` cites Wood Mackenzie, *Supply shortages and an inflexible market give rise to high power transformer lead times* (B. Boucher, 2 Apr 2024): transformer lead times rose from about 50 weeks (2021) to 120 weeks on average (2024); large substation and GSU units take 80-210 weeks. <https://www.woodmac.com/news/opinion/supply-shortages-and-an-inflexible-market-give-rise-to-high-power-transformer-lead-times/>

## 3. Real photos (Wikimedia Commons)

Downloaded through the Commons API (`scripts/data/fetch_photos.py`) with a descriptive user agent. Only CC BY, CC BY-SA, CC0 and public-domain files were accepted. Scaled copies are kept in `data/sources/commons/`. Each capture is a **derivative**: cropped, perspective-warped, re-lit, noised, JPEG-recompressed, with synthetic labels composited on. Derivatives of CC BY-SA photos are shared under the same CC BY-SA license as their source. Photos were chosen to contain no people. Two candidates that showed people (`cabtray`, `warehouse2`) were downloaded during selection and are **not used** in any capture. Visible third-party brand marks in a background (for example a York or MGE logo) belong to that photo and are not claims about the project's equipment.

| Key | Used in | Title | Author | License | Source |
|---|---|---|---|---|---|
| `ahu_beem` | cap_006, cap_029, cap_030 (video) | File:HVAC Air Handler Unit, pic1.JPG | Alf van Beem | CC0 | <https://commons.wikimedia.org/wiki/File:HVAC_Air_Handler_Unit,_pic1.JPG> |
| `ats` | cap_012, cap_020 | File:Generator Transfer Switch Full.jpg | Robert.Harker | CC BY-SA 3.0 | <https://commons.wikimedia.org/wiki/File:Generator_Transfer_Switch_Full.jpg> |
| `chiller_bgsu` | cap_026 | File:Chiller Plant Interior.jpg | Mbrickn | CC BY-SA 4.0 | <https://commons.wikimedia.org/wiki/File:Chiller_Plant_Interior.jpg> |
| `chiller_york` | cap_031 | File:Chiller.jpg | P199 | Public domain | <https://commons.wikimedia.org/wiki/File:Chiller.jpg> |
| `chillers_rochester` | cap_025, cap_035 | File:Chillers in a district cooling.jpg | Z22 | CC BY-SA 4.0 | <https://commons.wikimedia.org/wiki/File:Chillers_in_a_district_cooling.jpg> |
| `gen_bank` | cap_023 | File:Una batteria di grossi generatori alimentati a gasolio in un Data Center in via di ultimazione.jpg | Lapalmauz | CC BY-SA 4.0 | <https://commons.wikimedia.org/wiki/File:Una_batteria_di_grossi_generatori_alimentati_a_gasolio_in_un_Data_Center_in_via_di_ultimazione.jpg> |
| `gen_cat` | cap_004 | File:Cat Emergency Gen-Set.jpg | Bryansfiles | CC BY-SA 3.0 | <https://commons.wikimedia.org/wiki/File:Cat_Emergency_Gen-Set.jpg> |
| `gen_dc` | cap_030 (video) | File:Data center backup generators.jpg | Rsparks3 | CC0 | <https://commons.wikimedia.org/wiki/File:Data_center_backup_generators.jpg> |
| `laydown` | cap_009 | File:Storage site - geograph.org.uk - 5944614.jpg | John Baker | CC BY-SA 2.0 | <https://commons.wikimedia.org/wiki/File:Storage_site_-_geograph.org.uk_-_5944614.jpg> |
| `laydown2` | cap_015 | File:Construction Storage Site in Cape Town CBD.jpg | Husskeyy | CC BY-SA 4.0 | <https://commons.wikimedia.org/wiki/File:Construction_Storage_Site_in_Cape_Town_CBD.jpg> |
| `pdu` | cap_028, cap_030 (video) | File:UPS PDU Power Mgmt Module.jpg | Robert.Harker | CC BY-SA 3.0 | <https://commons.wikimedia.org/wiki/File:UPS_PDU_Power_Mgmt_Module.jpg> |
| `swgr` | cap_011, cap_021, cap_030 (video) | File:Electrical switchgear.JPG | P199 | Public domain | <https://commons.wikimedia.org/wiki/File:Electrical_switchgear.JPG> |
| `tx_2024` | cap_030 (video) | File:Pad-mounted Transformer Photo 2024.jpg | Simon-says-elkay | CC BY-SA 4.0 | <https://commons.wikimedia.org/wiki/File:Pad-mounted_Transformer_Photo_2024.jpg> |
| `tx_baltimore` | cap_024 | File:Pad mount substation in Baltimore County, MD.jpg | Middle river exports | CC0 | <https://commons.wikimedia.org/wiki/File:Pad_mount_substation_in_Baltimore_County,_MD.jpg> |
| `tx_vermont` | cap_019 | File:Pad-mounted electrical transformer.jpg | Tessa Bury | CC BY 4.0 | <https://commons.wikimedia.org/wiki/File:Pad-mounted_electrical_transformer.jpg> |
| `ups_mge` | cap_010, cap_034 | File:MGE Uninterruptible Power Supply at NERSC.jpg | Derrick Coetzee from Berkeley, CA, USA | CC0 | <https://commons.wikimedia.org/wiki/File:MGE_Uninterruptible_Power_Supply_at_NERSC.jpg> |
| `warehouse` | cap_001, cap_014 | File:Warehouse md17.jpg | w:User:Paranoid | Public domain | <https://commons.wikimedia.org/wiki/File:Warehouse_md17.jpg> |

## 4. Synthetic parts and how they were made

- **Nameplates, asset tags, crate stencils, door-tag signs, OS&D hold tags** are drawn with PIL (`render_media.py`) and composited onto the real photos. Each gets a perspective warp, slight blur, sensor noise, a glare blob (heavy on purpose for cap_025 "CH-48" and cap_028 "PDU-2?") and JPEG artifacts. All text on them is fictional project data.
- **Packing slips, bills of lading, delivery tickets, the whiteboard and the handwritten transfer note** are rendered as documents with PIL (system fonts Helvetica, Menlo, Noteworthy, Marker Felt and Bradley Hand). They are then "photographed": perspective, paper crumple shading, uneven light, a shadow band, and partial glare or occlusion.
- **Voice notes and the meeting** use macOS `say` with several built-in voices (one per synthetic role), converted with ffmpeg to 16 kHz mono WAV. The meeting is stitched per turn with natural pauses, fillers, nicknames and a reversal. Transcripts with timings are in `truth/` only.
- **The site-walk video** is a set of Ken-Burns pans over capture-style frames built from the real photos, stitched with ffmpeg, with `say` narration aligned per segment. Segment timings go to `truth/video_segments_<capture>.json`, never into `captures/`.
- **Drawings** (`planned/drawings/*.svg`, plus PDF exports through rsvg-convert) are generated floor plans: column grid, room polygons (`id` = svg_element_id, `data-room`), doors, equipment symbols (`data-tag`), north arrow and title block.

- planned/steps.csv: added 16 Dec 2026 for ordered dependencies; dates written from scenarios.md; not read by the findings engine.
- planned/authority.json: added 16 Dec 2026 for contradicting decisions; who may pick between two decisions, by the earlier decision's action; read only by the ticket engine.
