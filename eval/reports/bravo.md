# Evaluation: bravo

Provider: `cache`
Replay: Replayed 12 capture(s); 10 new finding(s) still active (2 SHORT_SHIPMENT, 2 VERIFIED_MATCH, 2 AMBIGUOUS_IDENTITY, 1 SPEC_MISMATCH, 1 INSTALL_BEFORE_APPROVAL, 1 DAMAGED_ON_ARRIVAL, 1 WRONG_LOCATION); 10 active in total

## Extraction coverage

11/12 captures have cached extractions.
Partial; findings and query scores are provisional because some captures had no extraction cache.

## Findings

Precision 0.636 · Recall 0.700 · F1 0.667

| Code | Expected | Predicted | Matched | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| AMBIGUOUS_IDENTITY | 1 | 2 | 1 | 0.500 | 1.000 | 0.667 |
| DAMAGED_ON_ARRIVAL | 0 | 1 | 0 | 0.000 | 0.000 | 0.000 |
| DECISION_NOT_IN_SYSTEM | 1 | 0 | 0 | 0.000 | 0.000 | 0.000 |
| INSTALL_BEFORE_APPROVAL | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| SHORT_SHIPMENT | 0 | 2 | 0 | 0.000 | 0.000 | 0.000 |
| SPEC_MISMATCH | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| STALE_RECORD | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |
| UNMATCHED_ITEM | 1 | 0 | 0 | 0.000 | 0.000 | 0.000 |
| VERIFIED_MATCH | 3 | 2 | 2 | 1.000 | 0.667 | 0.800 |
| WRONG_LOCATION | 1 | 1 | 1 | 1.000 | 1.000 | 1.000 |

## Calibration (confidence vs precision)

| Confidence | Findings | Correct | Precision | Needs human |
|---|---:|---:|---:|---:|
| [0.00, 0.50] | 2 | 1 | 0.500 | 2 |
| [0.50, 0.70] | 2 | 0 | 0.000 | 2 |
| [0.70, 0.85] | 4 | 3 | 0.750 | 0 |
| [0.85, 1.00] | 3 | 3 | 1.000 | 0 |

## Links

8/18 correct (0.444).

## Queries

6/8 passed.

## Evidence audit

0 violations across 171 evidence references.

## Telemetry

Total replay latency: 161 ms.

- gemini-3.1-flash-lite: 0 call(s), 11 cache hit(s), $0.000000