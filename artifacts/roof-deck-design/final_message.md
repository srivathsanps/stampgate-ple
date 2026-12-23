The roof deck design for Building A of the DC-2 Helena Data Centre has been completed. 

### Design Decisions and Results
- **Deck Material**: 18 gage steel deck was selected for its availability (4-week lead time) and cost-effectiveness.
- **Zoning**: The roof is divided into 4 zones (Z3, Z2, Z1, Z1') using a 6-ft and 12-ft module to satisfy both the wind pressure zones and the constructability requirement of < 14 rectangles. A total of 13 rectangles were used.
- **Gravity Loads**: The design accounts for a flat roof snow load of 43.66 psf and significant drift surcharges from the RTU-1, MEP-PH-1, SCR-N, and Parapet obstructions. The governing gravity scenario is S04 (snow with drifts), particularly in Zone 1' due to RTU-1.
- **Wind Uplift**: Wind uplift is governed by Zone 3 (corner) with a net pressure of -101.2 psf. The attachment pattern (36/7 for perimeters and 36/4 for interior) is designed to resist these uplift forces.
- **Lateral Diaphragm**: The diaphragm is classified as **Semi-Rigid**. The design provides sufficient in-plane shear capacity, chord strength, and collector strength (including Omega_0 amplification) to transfer wind and seismic forces to the braced frames.
- **Cost Optimization**: The design uses the cheapest available siderlap connector (Button Punch) and optimizes the fastener pattern (36/4 vs 36/7) to minimize the Bill of Materials.

### Deliverables
- `deck_design.xlsx`: Full design data, including Design Basis, Drifts, CalcSummary, Diaphragm, and BOM.
- `roof_deck_plan.dxf`: Plan showing zone rectangles (S-DECK-ZONE), labels (S-DECK-TEXT), framing (S-FRAMING), and openings (S-OPENING).
- `constraint_register.xlsx`: Register of all governing requirements applied.
- `design_basis.md`: Engineering narrative of the design process.

### Governing Documents
- EOR-DC-RD-01 Rev 2: Structural Design Criteria
- LAT-2026-003: Lateral Analysis Report
- M-401 Rev C: Mechanical Equipment Plan
- S-101 Rev 3: Structural Framing Plan
- SNOW-2026-014: Site-Specific Snow Case Study

### Assumptions
- The diaphragm is analyzed as a semi-rigid element.
- Boundary conditions for the deck are continuous over three spans.
- All sidelap connectors are button punches.

Files: /filesystem/final_batch4__structural_task7_roof_deck_design__blind/output/submission.zip