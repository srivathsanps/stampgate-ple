I have completed the first version of the turnover package for the PCW cleaning, flushing, and passivation campaign at the Tull Creek Data Hall.

The deliverable `output/submission.zip` contains:
1. `flush_plan.csv`: Details the hydraulic and procedural stages for all 8 circuits (C1-C8), including flow, velocity, and water/discharge volumes.
2. `chemistry_plan.csv`: Specifies the cleaning and passivation programs, including product dosages and targets.
3. `acceptance_matrix.csv`: Lists the gates and parameters (conductivity, pH, inhibitor residual, bacteria, etc.) for each circuit.
4. `schedule.csv`: Provides the temporal sequencing of activities and resource requirements.
5. `resources.json`: Summarizes skid assignments, water/discharge profiles, and estimated costs.
6. `constraint_register.csv`: Documents the hard requirements applied from the project specifications and standards.
7. `MOP.md`: Provides the execution narrative, design basis with governing constraints and margins, and a safety section.

Key Design Basis:
- Circuits were identified using P&ID and Schedule M-603.
- Hydraulic calculations follow DOE-HDBK-1012/3-92 as required by Spec 23 25 16.
- Rinse displacements were calculated using the project mixing model (eta=0.62 or 0.45).
- The programme adheres to the site water allocation (62,000 gal/day metered) and discharge limits (540,000 gal total).

Note: Due to the lack of text in the scanned Municipal Water Analysis (SW-02), I have used conservative placeholder values for rinse acceptance criteria which will be refined upon receipt of legible data. All other engineering values are derived from the provided documents.

Files: /filesystem/final_batch4__mechanical_task5_pcw_flush_mop__blind/output/submission.zip