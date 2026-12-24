The validation of the E119 companion simulation for the Ocotillo WUI assembly has been completed. 

The simulation (S = 131 min) does not validate against the certified test (D = 118 min from Red Butte Report RBFMT-25-0918). The model error E = +13 min exceeds both the 10% acceptance criterion (11.8 min) and the combined validation uncertainty (u_val = ±9 min). The discrepancy is resolved as a model error. The largest prediction that would have cleared the criterion is 129.8 min.

Key findings:
- Governing Criterion: Single-point unexposed-face temperature rise (181 °C rise), reached at 131 min in the run.
- Model Diagnostics: The time separation between criteria was 45 min in the test vs 46 min in the run. The governing point sat 85 °C above the mean in the test vs 91.1 °C in the run, suggesting an over-prediction of local thermal bridging.
- Rework: Required on local mesh or material properties; logs indicate rework has been started (attempt 3 on 10/09/2025).
- Wildfire Claim: This validation only establishes fidelity against ASTM E119 and does not support a WUI wildfire claim. Closing that gap requires WUI-specific testing or model validation.
- Bianca's Figure: The 129 min figure is inadmissible as D per CFDME-QA-VAL-002, Section 6.

Deliverables:
- output/validation_memo.docx: Formal validation memo with all required comparisons, error analysis, and stamp language.
- output/bianca_blurb.txt: A short paragraph for immediate client communication.

Governing Documents:
- Red Butte Report RBFMT-25-0918 (Test Data)
- Ironwood Certification IWFPE-CERT-25-0374 (Assembly/Rating)
- CFDME-QA-VAL-002 (Validation Procedure)
- ASTM E119 (Standard Methodology)

Files: /app/files/output/validation_memo.docx, /app/files/output/bianca_blurb.txt