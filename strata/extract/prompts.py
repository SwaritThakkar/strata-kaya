"""Versioned extraction prompts, one per capture kind.

The model only *reads*. It never sees the project's planned records, so it cannot
copy a tag it was told about: every value must be visible or audible in the capture.
Bump the version in strata/config.py PROMPT_VERSIONS when a prompt changes.
"""

from __future__ import annotations

from strata.config import PROMPT_VERSIONS

_COMMON_IMAGE = """
Rules (strict):
- Report ONLY what is literally visible. Never guess, complete or "correct" a tag, model or serial.
  If characters are unreadable, copy what you can see and lower the confidence.
- Every field has its own box_2d = [ymin, xmin, ymax, xmax] on a 0-1000 grid around the exact pixels
  you read it from, and a confidence 0..1 (how sure you are of the exact characters).
- Leave a field null when it is not present. Do not invent units.
- Numeric ratings go in `attributes` with a lower-case name such as kva, kw, tonnage, voltage, amps,
  phase, hz, weight, btu; value is the number as printed, unit as printed.
"""

PROMPTS: dict[str, str] = {
    "nameplate": """You are reading a close-up photo of an equipment nameplate / data plate / asset tag on a construction site.
Return one item in `items` for the plate with: manufacturer, model, serial, tag (the project asset tag /
equipment mark such as letters-digits on a sticker, if any), equipment_type (e.g. chiller, generator,
transformer, switchgear, AHU, pump, panelboard), all ratings as attributes.
Also return every legible line of text in `texts` (role=label).""" + _COMMON_IMAGE,

    "slip": """You are reading a packing slip / packing list / bill of lading / delivery ticket photographed at a construction site.
Fill `document`: po_number (the purchase order number exactly as printed), delivery_id (ticket / BOL / packing list
number), vendor, date, signature_present ("yes" if a receiver signature or initials are present, else "no"), and
notes = the receiver's handwritten or stamped annotations copied VERBATIM (for example "RECEIVED 5 - ONE SHORT",
"rec'd 2 of 2", "PARTIAL SHIPMENT 1 OF 2", "crate damaged"). Handwriting is often in the margin or at the bottom,
sometimes partly covered by glare: transcribe what is legible.
Return one entry in `items` for EVERY printed line of the shipped-goods table (do not skip lines, do not merge
lines). For each line fill: line_ref (line number as printed), description (the printed description text),
manufacturer, model / catalogue number, tag (equipment marks printed on the line, e.g. two marks separated by a
comma), qty (the printed quantity SHIPPED on this ticket, a number), uom, received_qty (a number the receiver wrote or
ticked against this line, or the count in a handwritten note when it clearly refers to this line; null if none),
and damage if a damage note is written against the line. Every field needs its own box_2d.
Also return all other legible text in `texts`.""" + _COMMON_IMAGE,

    "document": """You are reading a document dropped from a construction site (delivery ticket, RFI, field report, memo).
If it is a delivery document fill `document` and `items` exactly like a packing slip (qty = quantity shipped).
If it records a decision (e.g. relocate, hold, substitute, cancel equipment) add it to `decisions` with the verbatim
quote, the equipment it is about in subject_mentions (as written), to_location / from_location as written.
Return all legible text in `texts`.""" + _COMMON_IMAGE,

    "photo": """You are looking at a construction site photo (a room, a laydown yard, a delivery, installed or crated equipment).
For every piece of equipment or major material visible return an item with: box_2d around it, equipment_type,
description (short, visual: size, colour, packaging), manufacturer / model / tag / serial ONLY if you can read them
in the image, state = installed | crated | staged | unknown (crated = still in packaging / on skid, staged = set
down but not connected, installed = anchored or connected), damage = short description of visible damage
(dents, broken crate, leaks, bent panels) or null if none.
Return every readable sign, door tag, room number, label and stencil in `texts` with role signage | door_tag |
label | drawing_ref, each with its box.""" + _COMMON_IMAGE,

    "whiteboard": """You are reading a photo of a whiteboard, a marked-up drawing or a handwritten note on site.
Transcribe each legible line into `texts` (role=handwriting) with its box.
For every decision written there (move / relocate, hold, cancel, substitute, approve or release equipment or work),
add a `decisions` entry: action, the verbatim quote, subject_mentions as written (tags, nicknames like
"the old Zenith skid"), to_location / from_location as written, override_words if it explicitly replaces an earlier
plan ("instead", "scratch", "revised", "not X"), and the box of the words.
Add `mentions` for every equipment or location reference (kind equipment | location).""" + _COMMON_IMAGE,

    "voice": """You are transcribing a voice note or meeting recorded on a construction site (voices are synthetic).
1. `segments`: the full transcript as consecutive segments with t_start / t_end in seconds from the start of the
   audio, the verbatim text, and speaker_role if the speaker states a role (superintendent, project_engineer,
   foreman, ...); never a personal name.
2. `decisions`: every decision or instruction about equipment, material or work: action = move | hold | cancel |
   substitute | approve | release | other; quote = the exact words; subject_mentions = how the equipment is named
   (tag as spoken e.g. "K L seven" -> "KL-7" only if spelled out, nicknames like "the old Zenith skid", or
   "this one"); to_location / from_location as spoken (e.g. "nine-oh-eight", "level 9 boiler room", "the east lot");
   override_words = words that replace an earlier decision ("instead", "scratch that", "actually", "change of plan");
   t_start / t_end of the quote; confidence.
3. `mentions`: every equipment or location reference with t_start / t_end (kind equipment | location).
Report only what is said. Do not infer decisions that were not spoken.
4. duration_s: total audio length in seconds.""",
}
PROMPTS["ocr"] = """Transcribe every legible piece of text in this image, including table cells (one entry per cell),
printed numbers and handwriting, into `texts`. For each: the exact text, role (label | handwriting | signage |
other), confidence, and box_2d. Do not summarise, interpret or skip anything.""" + _COMMON_IMAGE
PROMPTS["meeting"] = PROMPTS["voice"]
PROMPTS["video"] = PROMPTS["photo"]  # frames use the photo prompt; the audio track uses the voice prompt

IMAGE_KINDS = {"nameplate", "slip", "photo", "whiteboard", "document", "ocr"}
AUDIO_KINDS = {"voice", "meeting"}


def prompt_for(kind: str) -> tuple[str, str]:
    """(prompt_text, prompt_version)"""
    return PROMPTS[kind], PROMPT_VERSIONS[kind]
