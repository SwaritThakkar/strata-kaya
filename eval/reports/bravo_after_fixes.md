# Evaluation: bravo

Provider: `cache`
Replay: Replayed 12 capture(s); 8 new finding(s) still active (2 VERIFIED_MATCH, 1 SPEC_MISMATCH, 1 INSTALL_BEFORE_APPROVAL, 1 UNMATCHED_ITEM, 1 DECISION_NOT_IN_SYSTEM, 1 WRONG_LOCATION, 1 AMBIGUOUS_IDENTITY); 8 active in total

## Extraction coverage

12/12 captures have cached extractions.
Complete.

## Findings

Precision 1.000 · Recall 0.900 · F1 0.947

| Code | Expected | Predicted | Matched | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| AMBIGUOUS_IDENTITY | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| DECISION_NOT_IN_SYSTEM | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| INSTALL_BEFORE_APPROVAL | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| SPEC_MISMATCH | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| STALE_RECORD | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| UNMATCHED_ITEM | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| VERIFIED_MATCH | 3 | 2 | 2 | 1.000 | 0.667 | 0.800 |
| WRONG_LOCATION | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |

## Calibration (confidence vs precision)

| Confidence | Findings | Correct | Precision | Needs human |
|---|---:|---:|---:|---:|
| [0.00, 0.50] | 1 | 1 | 1.000 | 1 |
| [0.50, 0.70] | 0 | 0 | - | 0 |
| [0.70, 0.85] | 4 | 4 | 1.000 | 1 |
| [0.85, 1.00] | 4 | 4 | 1.000 | 1 |

## Links

16/18 correct (0.889).

## Queries

6/8 passed.

## Evidence audit

0 violations across 196 evidence references.

## Telemetry

Total replay latency: 204 ms.

- gemini-3.1-flash-lite: 0 call(s), 12 cache hit(s), $0.000000