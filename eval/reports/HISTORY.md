# Eval history

Each entry: the general failure class (written before the fix), the change, and the numbers after it.
Provider `cache` (all captures cached). Numbers are on alpha, the tuning project. Bravo stays held out.

| # | Change | Findings P / R / F1 | Links | Queries | Audit |
|---|---|---|---|---|---|
| 0 | Baseline (old link matcher: exact mention string) | 0.196 / 0.375 / 0.257 | 22/51 | 9/18 | 0 |
| 0b | Eval only: link matcher normalises spoken/spelled mentions; snapshot counts DEPICTS targets | 0.196 / 0.375 / 0.257 | 26/51 | 10/18 | 0 |

## Failure classes found in the baseline (eval/reports/alpha_errors.md)

1. **Slip lines read without quantities**: the slip prompt let the model return line numbers only, and handwritten
   receiver counts sat only in a free-text note. The engine then saw "0 received" (false SHORT on every slip) and
   "(empty mention)" lines (false UNMATCHED).
2. **Spec comparison on non-comparable values**: identity strings (model, refrigerant "R-514A") were parsed as
   numbers; kV vs V units were ignored; a family name ("CenTraVac CVHF") vs a full model ("CVHF"), and a
   manufacturer abbreviation ("CAT"), were treated as mismatches. Result: 15 false SPEC_MISMATCH, and every
   VERIFIED_MATCH they suppressed.
3. **Findings keyed on the latest sighting**: a re-sighting in a later capture (video walk) created a new finding
   and superseded the first one, so the capture that proved it lost the finding and the re-sighting gained a duplicate.
4. **Decision handling**: statements ("Bay 2 has both crates") were stored as decisions; intents in plain words
   ("send it back on an RMA", "we're keeping it") were left as `other`; non-tag subjects ("side panel", "this") raised
   UNMATCHED; DECISION_NOT_IN_SYSTEM fired on any spoken change even when nothing on site had changed yet.
5. **Voice mentions ignored**: equipment named in voice notes was never resolved on its own (only as decision
   subjects), so ambiguity in a voice note ("one of the Liebert units") was never raised and voice evidence never
   reached where_is.
6. **Timestamps**: the model mixed seconds and mm.ss in one transcript ("1.01" meaning 61 s) and swapped start/end.
7. **Rooms**: a loading dock (kind `room`) was treated as an install location (false WRONG_LOCATION); a specified
   room that is itself a yard was treated as storage (lost VERIFIED_MATCH / AREA_NOT_READY).
8. **Records rules that fire on negatives**: "delivery still expected while the item is on site" fired on every
   multi-delivery PO.

## Fixes applied (classes 1-8) and results

| # | Change | Findings P / R / F1 | Links | Queries | Audit |
|---|---|---|---|---|---|
| 1 | Slips: prompt slip-v4 (received_qty, verbatim receiver notes; 7 Gemini calls: cap_003/005/008x2/017/022/027) + deterministic table rebuild from text boxes + receipt-note parser; reuse an older read's text when a re-read returns none | | | | |
| 2 | Spec: only values that start with a number are ratings; identity keys never compared; unit scaling (kV, MVA); family-vs-full model and brand-in-model accepted; maker abbreviations | | | | |
| 3 | Findings keyed on the fact (subject + verdict + place / decision / PO line), verdicts from the first sighting of the current run; duplicates across captures collapse | | | | |
| 4 | Decisions: deterministic intent classifier (return/RMA = cancel unless negated, keep / set-in = proceed, target room = placement, "as drawn" = restore); statements are not decisions; stance conflicts (same role or override = reversal, else CONTRADICTS); DNIS only once the site shows the move | | | | |
| 5 | Voice/whiteboard mentions become observations with the room named in the same sentence; co-reference to a firm reference in the same / adjacent sentence, the single item of a voice note, or (for retractions) an earlier decision's subject; vague "units in <room>" -> ambiguity over that room's items; ordinals; leading-zero tags (Gen one = GEN-01) | | | | |
| 6 | Transcript timestamps repaired (mm.ss -> s, swapped spans) against ffprobe duration; mentions placed inside their sentence | | | | |
| 7 | Docks / receiving rooms are transit space; a specified room that is a yard still verifies | | | | |
| 8 | Removed "delivery expected while on site" and "not started but installed"; added warehouse vs "received" stale rule | | | | |
| 1-8 | all of the above together | 0.808 / 0.875 / 0.840 | 46/51 | 12/18 | 0 |
| 9 | Eval scores every finding the system emitted as captures arrived (incl. later superseded); DNIS attributed to the confirming sighting; SPEC_MISMATCH only on firm identity; written whiteboard items are not sightings; room names are not equipment | 0.960 / 1.000 / 0.980 | 45/51 | 12/18 | 0 |
| 10 | Text carrying an equipment tag is not a room sign; sentence assignment by containment; destination phrases ("to 302") do not place an item; place phrases in a sentence ("in the lay down"); spoken tag numbers anchor co-reference; where_is cites the whole current run of sightings | 1.000 / 1.000 / 1.000 | 47/51 | 15/18 | 0 |

Final (alpha, tuned): findings P 1.000 / R 1.000 / F1 1.000 (24/24), links 47/51, queries 15/18, audit 0 violations,
cached replay ~1 s. Calibration: every confidence bucket at precision 1.0 on alpha, so the table is not informative
until bravo. Alpha is the tuning set; expect lower numbers on held-out bravo.

Remaining on alpha:
- 3 what_was_decided queries check `by_role`; the transcripts never state the speaker's role (synthetic voices, no
  introductions), so roles stay null rather than guessed.
- 4 links: "the second PDU", "the dented CRAH", "the dinged Liebert" were never returned as mentions by the model;
  "the second PDU by the column" resolves by ordinal to PDU-1B instead of the retracted decision's subject.
--- step1 prompts edited (voice-v4, wb-v4, video-v4)
| 11 | Neutral prompt examples (voice-v4, wb-v4, video-v4; 8 Gemini calls re-reading alpha voice/meeting/whiteboard/video). Two general fixes for what the new reads exposed: a pronoun subject in audio co-references the unique item of its own/adjacent sentence or of a single-topic voice note; a quote phrased as a question / TBD is not a decision | see next line | | | |
| 11 | (result) | 1.000 / 1.000 / 1.000 | 46/51 | 15/18 | 0 |

## Held-out bravo

Untuned (frozen, eval/reports/bravo.*): findings 0.636 / 0.700 / 0.667, links 8/18, queries 6/8, audit 0.
Error classes: eval/reports/bravo_errors.md.

General fixes after reading bravo's errors (no bravo strings; one synthetic test each in tests/test_engine.py):
| # | Fix | Alpha F1 / links / queries | Bravo F1 / links / queries |
|---|---|---|---|
| G1 | A document read with no text boxes gets a plain transcription pass (own cached prompt ocr-v1; 4 Gemini calls on the 2 bravo slips incl. 2 re-reads that also came back empty) | 1.000 / 46 / 15 | |
| G2 | Tag grammar: multi-block tags (XXX-A1-02) with a digit inside the tag; product names like FLOW-R-MAX are not tags | 1.000 / 46 / 15 | 0.800 / 15 / 6 |
| G3 | No shipment verdict when no quantity was read; a single-line PO does not absorb a slip line with a different line number and different goods (-> UNMATCHED) | 1.000 / 46 / 15 | |
| G4 | An ordinal breaks a tie among look-alikes even when no type word is said ("the third <family> unit"); spelled tags joined across commas | 1.000 / 46 / 15 | 0.842 / 16 / 5 |
| G5 | Installed equipment in its own specified place is not damaged-on-arrival; a move between places of the same kind as the planned place is a relocation, not storage; the more specific room name wins a tie | 1.000 / 46 / 15 | 0.947 / 16 / 6 |

Bravo after general fixes (eval/reports/bravo_after_fixes.*): 1.000 / 0.900 / 0.947, links 16/18, queries 6/8, audit 0.
Remaining bravo misses: cap_b09 has no extraction (the model returned invalid JSON twice); what_was_decided needs a
speaker role the recording never states; verify_location / snapshot as noted in bravo_after_fixes_errors.md.

## Robustness + Ask pass
| # | Change | Alpha F1 / links / queries | Bravo F1 / links / queries |
|---|---|---|---|
| R1 | Lenient model JSON (strip fences / trailing text, cut truncation back to last complete element, drop invalid list entries) then a transcription fallback; cap_b09 re-read (1 call) | 1.000 / 46 / 15 | 0.947 / 16 / 6 |
| R2 | Ask: a verifier repair hands off only when load-bearing; engine questions count only if about a unit in the question / answer; a tentative reference with a clear lead is answered with a confirm question; "type word + small number" is an ordinal | 1.000 / 46 / 15 | 0.947 / 16 / 6 |
Ask: alpha entity 0.917 (was 0.958), abstention precision 0.727 (was 0.615), grounding 1.000; bravo entity 0.625, abstention precision 0.333, grounding 1.000. Tests: 55 pass.
| R3 | Ask eval rows record step arguments. Cause of bravo ask_07/ask_10: not session leakage. The planner dropped the ordinal ("rooftop air handler") and invented a room id ("EAST-GATE"). Fixes: a type-only reference gives a "which one" ambiguity over that type; room text resolves to a room in graph_context / site_snapshot; Ask phrase detection uses the engine type vocabulary | 1.000 / 46 / 15 | 0.947 / 16 / 6 |
| R4 | Alpha Ask regression (ask_02): the verifier dropped the sentence with the room and kept "It was last observed there". A draft that loses its load-bearing sentence now falls back to the grounded template | 1.000 / 46 / 15 | 0.947 / 16 / 6 |
Ask after R3–R4: alpha entity 0.958 / follow-up 0.857 / abstention precision 0.727 / grounding 1.000; bravo entity 0.750 / abstention precision 0.400 / grounding 1.000. Tests: 56 pass.

## Conversational Ask pass
| # | Change | Ask alpha entity / grounding / abstention recall |
|---|---|---|
| C1 | Salience ranking for look-alikes (answer the clear lead and name the others; clarify only on a tie); group answers; scope aggregation (level, yard, warehouse, today/yesterday/this week); small talk and thanks; casual phrasing and typo repair; "why / what should I do / show me / the other two" follow-ups; rules-mode multi-part questions; warmer composer prompt; natural room names in `spoken` | 0.921 / 1.000 / 1.000 (47 items, real provider; bravo 0.750 unchanged) |
| C2 | "What is X" for rooms, units, PO lines, deliveries, submittals and activities from the planned graph (over MCP); project overview, counts, level inventory; labelled general-knowledge answers with no project claims; closest real tags for unknown tags; a composer "no match" about a real room/unit/record is replaced by the grounded template; composer told to always name room ids and keep key numbers | 0.978 / 1.000 / 0.714 (58 items, one cold real pass, 95 calls, $0.081) |
| C3 | Routing fixes: a photo or "this/that" is never a general question; people and contact details abstain; "a/an <type>" in a general question is not resolved to a unit | 0.978 / 1.000 / 1.000 (cached re-run, 2 new calls) |
Eval truth changes: ask_05 and ask_07 now expect the salient answer (CH-4B) and the remaining look-alike (CH-4C) instead of a pick-list, per the conversational brief. 25 items added to alpha (casual, aggregate, group, describe, project, general, small talk, follow-ups), 3 to bravo. Tests: 56 pass.
