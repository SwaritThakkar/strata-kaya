# Evaluation: alpha

Provider: `cache`
Replay: Replayed 35 capture(s); 24 new finding(s) still active (10 VERIFIED_MATCH, 3 CONFLICTING_DECISIONS, 2 AMBIGUOUS_IDENTITY, 1 SHORT_SHIPMENT, 1 DAMAGED_ON_ARRIVAL, 1 UNMATCHED_ITEM, 1 OVER_SHIPMENT, 1 INSTALL_BEFORE_APPROVAL, 1 AREA_NOT_READY, 1 SPEC_MISMATCH, 1 DECISION_NOT_IN_SYSTEM, 1 WRONG_LOCATION); 24 active in total

## Extraction coverage

35/35 captures have cached extractions.
Complete.

## Findings

Precision 1.000 · Recall 1.000 · F1 1.000

| Code | Expected | Predicted | Matched | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| AMBIGUOUS_IDENTITY | 2 | 2 | 2 | 1.000 | 1.000 | 1.000 |
| AREA_NOT_READY | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| CONFLICTING_DECISIONS | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| DAMAGED_ON_ARRIVAL | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| DECISION_NOT_IN_SYSTEM | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| INSTALL_BEFORE_APPROVAL | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| OVER_SHIPMENT | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| SHORT_SHIPMENT | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| SPEC_MISMATCH | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| STALE_RECORD | 2 | 2 | 2 | 1.000 | 1.000 | 1.000 |
| UNMATCHED_ITEM | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| VERIFIED_MATCH | 10 | 10 | 10 | 1.000 | 1.000 | 1.000 |
| WRONG_LOCATION | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |

## Calibration (confidence vs precision)

| Confidence | Findings | Correct | Precision | Needs human |
|---|---:|---:|---:|---:|
| [0.00, 0.50] | 2 | 2 | 1.000 | 2 |
| [0.50, 0.70] | 6 | 6 | 1.000 | 6 |
| [0.70, 0.85] | 7 | 7 | 1.000 | 2 |
| [0.85, 1.00] | 11 | 11 | 1.000 | 0 |

## Links

46/51 correct (0.902).

## Queries

15/18 passed.

## Evidence audit

0 violations across 794 evidence references.

## Telemetry

Total replay latency: 1252 ms.

- gemini-3.1-flash-lite: 0 call(s), 35 cache hit(s), $0.000000