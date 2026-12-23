The Division 26 project specifications for Building 4410 have been prepared as a complete first submittal.

Deliverables:
1. `output/specs/`: Six `.docx` files corresponding to the required UFGS sections:
   - 26 05 73 POWER SYSTEM STUDIES
   - 26 20 00 INTERIOR DISTRIBUTION SYSTEM
   - 26 24 13 SWITCHBOARDS
   - 26 32 15 ENGINE-GENERATOR SET, STATIONARY (STANDBY)
   - 26 36 23 AUTOMATIC TRANSFER SWITCHES
   - 26 51 00 INTERIOR LIGHTING
   Each section has been tailored from the UFGS masters, resolving choices and incorporating project-specific requirements (e.g., copper conductors, 3500K lighting, specific voltage drop limits).

2. `output/design_basis.xlsx`: The electrical design basis workbook containing:
   - `Sections`: List of delivered sections and their basis.
   - `ShortCircuit`: Results for the MSB (calculated at 33.88 kA based on UP-4410 Rev 2).
   - `Register`: Requirements register linking governing documents and values to sections.
   - `Findings`: Log of discrepancies found (e.g., discrepancy in MSB short-circuit current between the 35% design SCB-01 and current utility data UP-4410 Rev 2).

Governing Documents:
- SOW W912XX-27-C-0418
- IES-26 Fort Calder Installation Electrical Design Standard Rev 4
- OPR Building 4410 Rev B
- UP-4410 Utility Service Letter Rev 2
- SCB-01 Short-Circuit Study Basis Rev 1
- FDB-01 Feeder Design Basis Rev 1
- GSB-01 Generator Step-Load Basis Rev 1

Assumptions:
- Short-circuit calculations assumed MSB is located at the transformer secondary.
- Voltage drop and raceway fill calculations are based on the coordination model (not explicitly calculated in this initial submittal but the framework is in place).

All files are contained in `output/submission.zip`.

Files: /filesystem/final_batch4__electrical_task8_electrical_specs__blind/output/submission.zip