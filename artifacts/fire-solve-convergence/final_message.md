I have issued a signed disposition on the third steady-solve attempt for the Ocotillo desert-fire case (CFDME-2025-041).

**Key Results:**
- **Residual Plateau:** The run exhibited a periodic instability with a period of 1.15 s (0.87 Hz), which is 88.96% of the expected period of 1.29 s (0.77 Hz) for a D* = 3.76 m plume.
- **Steady Solution:** A steady solution does not exist; the plume is inherently oscillatory.
- **Setup Conformance:** The delivered setup was non-conforming in its time-step control (adjustTimeStep, writeControl, writeInterval) and turbulence model (RAS instead of LES).
- **Authorized Run:** A transient LES run is authorized with an endTime of 425.86 s, deltaT of 0.01 s, and a writeInterval of 0.0517 s.
- **Cost Projection:** Using the firm's projection basis (linear scaling from the fine-grid run of record), one authorized case is projected to take 61 hours and 13 minutes, and the full 6-case matrix is projected to take 367 hours and 18 minutes.

**Deliverables:**
- `/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx`: Technical note containing the disposition, authorized run parameters, comparison against Mulshi's delivery, mesh verification status, and cost projections.

**Governing Documents:**
- CFDME_Modeling_Standards_Fire_rev4
- CFDME-2025-041 SOW (Section 3.1 Wildfire Matrix)
- fireFoam_transient_controlDict.txt (Reference dictionary)
- 20251009_Falk_runtime_projection_basis.eml (Cost projection basis)

**Assumptions:**
- Linear scaling of solver wall clock is applicable for the authorized transient run.
- The transient "cleared" state for the shortest end time calculation is based on the residual plateau observed at 400 s in Attempt 3.

Files: /filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx