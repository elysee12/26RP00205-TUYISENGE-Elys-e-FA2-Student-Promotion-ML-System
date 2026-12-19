# Model risk & limitations report

| Area | Finding | Mitigation / action |
|---|---|---|
| **Label validity** | PROMOTED / REPEAT / REVIEW are *synthetic historical labels*, not regulations. | Output is labelled advisory everywhere; Registrar confirms, Administrator approves with a written justification; official decision may differ from the model. |
| **Near-deterministic label** | One-feature rule on `failed_modules` reproduces ≈ 93 % macro-F1; the model largely re-learns the generator rule. | Disclosed in the notebook (§5.5). Real regulations (core modules, credit thresholds, reassessment rules) must be encoded/validated by the institution before any reliance. |
| **Small minority classes** | 22 REPEAT and 33 REVIEW rows overall; hold-out has 5 and 6. Perfect hold-out scores have very wide uncertainty (exact CI of recall ≈ 0.48–1.0 for 5/5). | Report per-class metrics and CIs; do not claim minority reliability; collect more labelled years; re-evaluate temporally. |
| **No temporal validation** | ≈ 96 % of data is from one academic year. | Add a forward-in-time back-test when 2026/27 outcomes exist. |
| **Uncalibrated scores** | SVM scores are a softmax of decision values; compressed (top class scores observed ≈ 0.70–0.76, others ≈ 0.06–0.24). | UI states “not calibrated probabilities”; never use as risk percentages. Calibrate with more data if probabilities are needed. |
| **Out-of-distribution input** | Trained on full-year records of 10 modules / 120 credits and 5 programmes. | Validator returns NOT_SCORED for other curriculum shapes or unseen programmes (e.g. “Agricultural Informatics”). |
| **Fairness / bias** | Gender, age, fees, names are excluded from inputs; gender used only for a post-hoc audit on out-of-fold predictions (small groups ⇒ low power). Programme is an input and may encode institutional differences. | Re-audit each release; review errors by programme; human review for every case; appeal route. |
| **Data quality** | 19 raw student rows removed/quarantined; imputed semester values (flagged) are not official marks. | Issue register + flags exported; live system never imputes. |
| **Privacy & retention** | Deployment DB stores student codes and marks only (no names/fees/gender). Demo data synthetic. | Role-based access, audit log, least-privilege DB account; define retention (e.g. delete predictions & snapshots after the appeal window) in institutional policy. |
| **Human appeal / correction** | Marks returned by the HoD withdraw any earlier recommendation or published decision until re-reviewed. | Students contact the Registrar; every correction is logged in `result_history` / `audit_logs`. |
| **Model supply chain** | `.joblib` is a pickle. | SHA-256 in metadata verified before load; only load self-exported files. |
| **Drift** | Live inputs may shift (new curricula, grading changes). | Admin “Model” page compares live vs training means and label mix; retrain offline. |

**Bottom line:** the model is a screening aid built on synthetic labels. A recommendation can **never** replace official academic regulations or human verification.
