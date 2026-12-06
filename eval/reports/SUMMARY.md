# Strata evaluation summary

Alpha is the project the rules were tuned on. Bravo is a held-out project (a hospital central utility plant with different vendors and tag naming) built independently. Its **untuned** column is frozen and was never edited. The "after general fixes" column comes from five general rules added in response to bravo's error classes. None of them contains a bravo string, and each has its own synthetic test. Alpha did not regress.

| Metric | Alpha (tuned) | Bravo untuned (frozen) | Bravo after general fixes |
|---|---|---|---|
| Captures with an extraction | 35/35 | 11/12 | 12/12 (cap_b09 repaired, but its tag was cut off) |
| Findings P / R / F1 | 1.000 / 1.000 / 1.000 | 0.636 / 0.700 / 0.667 | 1.000 / 0.900 / 0.947 |
| Entity links | 46/51 | 8/18 | 16/18 |
| Queries (where_is, decisions, as_of) | 15/18 | 6/8 | 6/8 |
| Evidence audit violations | 0 | 0 | 0 |
| Precision at confidence ≥0.85 / 0.70–0.85 / <0.70 | 1.00 / 1.00 / 1.00 | 1.00 / 0.75 / 0.25 | 1.00 / 1.00 / 1.00 |
| Ask entity accuracy / grounding / abstention recall | 0.978 / 1.000 / 1.000 (58 items, incl. casual, group, aggregate, describe, general) | 0.500 / 1.000 / 1.000 | 0.750 / 1.000 / 1.000 |
| Ask abstention precision (fewer needless hand-offs) | 0.538 (more hand-off items in the larger set) | 0.500 | 0.400 |
| Replay latency (cached) | ~1.3 s | ~0.2 s | ~0.2 s |
| Ask latency p50 / p95, cost per eval run | 34 ms / 1.1 s (4 new calls) | 11.6 s / 91.6 s, $0.025 (uncached, free-tier rate limit) | 38 ms / 5.0 s (3 new calls) |

## What generalizes, what doesn't, and how to read these numbers

- **Trust behavior generalizes.** On unseen data there were zero invented entities or citations, every Ask claim was grounded, uncertain answers went to a human, and higher confidence still meant more often right.
- **Recall depends on extraction quality.** Bravo's slips came back from the model without their text, and a spelled-out tag was garbled in the transcript.
- **Honest framing.** Alpha's 1.000 is a tuning-set score. Bravo's untuned 0.667 is the realistic first-contact number. It reached 0.947 only after general fixes made in response to bravo's errors.

## General fixes made after bravo

1. When a slip read returns no text, a plain-transcription pass runs and the table is rebuilt from it.
2. Tags can have several blocks (`AAA-B1-02`) as long as a digit is present. Product names like `POW-R-LINE` are not tags.
3. There is no shipment verdict without a read quantity. An extra slip line with a different line number and different goods stays unmatched.
4. An ordinal breaks ties between look-alike units without needing a type word. Tags spelled out across commas are rejoined.
5. Location and damage rules:
   - An installed unit in its specified place is not "damaged on arrival".
   - A move between places of the same kind as the planned place is a relocation.
   - The more specific room name wins a tie.

6. Model JSON that fails validation is repaired: code fences and trailing text are stripped, a truncated object is cut back to its last complete element, and list entries that still fail are dropped. If that fails, a plain-transcription pass runs.
7. Ask hands a question to a person after a verifier repair only when the dropped sentence was load-bearing, i.e. it named what was asked or the remaining answer no longer mentions it. An engine's question only counts when it is about a unit in the question or the answer.
8. Ask answers a tentative reference that has a clear lead, with a confirm question, instead of turning it into a pick-list. A type word plus a small number ("air handler 3") is an ordinal within that type.

9. A reference that only names a type ("the rooftop air handler") is answered as "which one?" over the units of that type, never as no_match. Room ids invented by a planner ("EAST-GATE") are resolved from their words. Ask's phrase detector uses the engine's type vocabulary.
10. When the verifier removes the load-bearing sentence of a drafted answer, Ask uses the deterministic grounded template answer instead of the remaining fragment. This removed the alpha follow-up regression.

## Known remaining gaps

- cap_b09 now repairs, but the repaired read lost the tag, so its VERIFIED_MATCH is still missed.
- Bravo Ask: ask_03 needs a speaker role the recording never states; ask_10 asks what arrived on a date, which the planner answers with snapshot / context tools rather than the delivery records.
- Decision queries that ask for a speaker role fail, because the recordings never say who is speaking. Strata leaves the role empty rather than guessing.
- One bravo room snapshot counts a voice-only mention as an observed item.
- Five alpha links are phrases the model never returned as mentions.

Details are in `HISTORY.md`, `bravo_errors.md`, `bravo_after_fixes.md` and `bravo_ask.md`.

## Conversational Ask (colleague pass)

Ask now handles general questions as well as lookups:
- **Look-alikes:** it ranks them by salience (open findings, decisions, sightings, conversation focus), answers about the clear lead and names the alternatives. It asks "which one?" only on a real tie.
- **Groups:** "the generators" and "generator stuff" get a per-unit summary.
- **Scopes:** "level 1", "the yard", "today", "this week", "what's open" are aggregated and ranked by severity.
- **Descriptions:** "what is <room / unit / PO / delivery / submittal / activity>" is answered from the planned graph over MCP.
- **Project questions:** project overview, counts, level inventory.
- **Follow-ups:** "why?", "what should I do?", "and the other two?".
- **Unknown tags** get the closest real tags.
- **Small talk and thanks** get a short reply.
- **Domain questions** get a brief, labelled general-knowledge answer with no project claims.

Every project fact still goes through the grounding verifier. Alpha Ask: entity accuracy 0.978, grounding 1.000, abstention
recall 1.000, 2/2 general answers clean. Bravo was not re-run with the model, to save quota. With the rule planner alone,
bravo entity accuracy is 0.778 and grounding 1.000.
