# App screenshots

Captured from the local Docker stack (same image as production) with freshly loaded synthetic demo
data, at 1440 px wide and 2× resolution, light theme unless stated. Regenerate with
`python scripts/capture_screenshots.py <credentials-file> docs/screenshots`.

| File | Shows | Suggested use |
|---|---|---|
| 01-login.png | Sign-in page | Ch. 4 security |
| 02-risk-queue.png | Risk-ranked queue with reasons and weight check | Ch. 4 officer workflow |
| 03-shipment-undeclared-electronics.png | CL-003677: goods map, weight +68%, reason cards, risk breakdown | Ch. 4 explainability; Ch. 5 case study |
| 04-shipment-repeat-personal-relief.png | CL-003862: repeated personal-effects relief (9 claims) | Ch. 5 case study; Ch. 6 memory across trips |
| 05-shipment-hs-misclassification.png | CL-003882: description contradicts HS code | Ch. 5 case study |
| 06-shipment-context-only-risk.png | CL-003910: no warnings, ranked by context alone | Ch. 6 what imaging cannot see |
| 07-decision-simulated-outcome.png | CL-003908 after Inspect: simulated finding, activity log | Ch. 4 decision and audit |
| 08-how-it-works.png | The five components and held-out results | Ch. 4 architecture |
| 09-supervisor-dashboard.png | Targeting curve, score distribution, flags | Ch. 4 supervisor view |
| 10-audit-trail-verified.png | Hash-chained log, chain verified | Ch. 4 accountability |
| 11-risk-queue-dark.png, 12-shipment-dark.png | Dark theme | Appendix F |

All shipments, traders and places are fictional.
