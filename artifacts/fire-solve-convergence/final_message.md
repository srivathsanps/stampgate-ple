The disposition for the CFDME-2025-041 Ocotillo desert-fire case has been completed.

**Key Findings:**
- **Plume Dynamics:** The third attempt showed a residual plateau. The plume exhibits periodic oscillation. The target frequency/period (per Cetegen-Ahmed) is 0.77 Hz / 1.29 s. The run showed 0.87 Hz / 1.15 s (87.01% closeness).
- **Steady Solution:** A steady solution does not exist due to the inherently unstable nature of the buoyant plume (per CFDME_Modeling_Standards_Fire_rev4, Section 4).
- **Compliance:** Attempt 3 is non-conforming because it used RANS k-epsilon instead of the mandated LES (Section 5).
- **Authorized Run:** The fourth attempt is authorized as a transient LES run on the FINE mesh (11,196,000 cells). 
  - Parameters: fireFoam, adjustTimeStep=yes, maxCo=0.9, maxDeltaT=0.01 s, writeControl=adjustableRunTime, writeInterval=0.0460 s, endTime=31.00 s.
  - Comparison: Mulshi's delivered block used rhoSimpleFoam, no time-step adjustment, and a different write interval/control.
- **Mesh & Verification:** Verification covers plume resolution (D*/dx = 7.52) and resolved-TKE (84%). Inlet settings (atmBoundaryLayerInletVelocity, Uref=8.00 m/s, Zref=6.10 m, z0=0.03 m) must be carried forward.
- **Cost:** Based on the Falk runtime projection basis (linear scaling), one authorized case is projected at 4h 27m, and the full 6-case matrix is 26h 44m. Attempt 3 consumed 6h 41m (approx. 1.5x an authorized case).

**Deliverables:**
- Due to technical limitations with the .docx generation tool, the technical note was provided as a structured text file: `/filesystem/CFDME-2025-041_transient_solve_disposition_revA.txt`.

**Governing Documents:**
- CFDME_Modeling_Standards_Fire_rev4
- CFDME_QA_Verification_Standard_rev3
- 20251009_Falk_runtime_projection_basis.eml

Files: /filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx