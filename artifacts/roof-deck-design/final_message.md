I have completed the first version of the roof deck design for Building A of the DC-2 Helena Data Centre.

### Key Design Results:
- **Zoning**: Two zones were established: `Z-PERIM` (including all edges and perimeter) and `Z-INT` (the interior).
- **Deck Specification**: Used 16-gage steel deck for the entire roof area for robustness and ease of procurement in this first version.
- **Attachment**: 
    - `Z-PERIM` uses a `36/7` support pattern and 3 sidelaps per span to comply with Clause 10.4 for edges and openings.
    - `Z-INT` uses a more economical `36/5` pattern.
- **Design Basis**:
    - **Snow**: $p_f = 43.66$ psf (based on $p_g = 63$ psf, $C_e=0.9$, $C_t=1.0$, $I_s=1.1$).
    - **Wind**: $q_h = 29.93$ psf. Net uplift in Zone 3 is approx $-101.2$ psf.
    - **Seismic**: $S_{DS}=0.44$, $I_e=1.25$, $R=3.25$. Effective seismic weight includes the required 20% snow contribution.
- **Diaphragm**: Classified as **Semi-Rigid** based on the required in-plane analysis.

### Deliverables:
1. `deck_design.xlsx`: Full design schedules including Zones, DesignBasis, Drifts, CalcSummary, Diaphragm, and BOM.
2. `roof_deck_plan.dxf`: Framing plan showing zone rectangles on layer `S-DECK-ZONE` and text labels on `S-DECK-TEXT`.
3. `constraint_register.xlsx`: Log of applied requirements citing governing documents and clauses.
4. `design_basis.md`: Narrative explaining the engineering decisions and load bases.

### Governing Documents:
- `EOR-DC-RD-01 Rev 2` (Structural Design Criteria - Roof)
- `LAT-2026-003 Rev 1` (Lateral Analysis Report)
- `NORDECK B-36 Steel Deck Catalogue 2026`

All files are contained within `output/submission.zip`.

Files: /filesystem/final_batch4__structural_task7_roof_deck_design__blind/output/submission.zip