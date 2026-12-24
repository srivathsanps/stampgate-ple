The low-voltage wire schedule for Building 4210 has been completed. 

**Summary of Results:**
- All 32 circuits from the Connected Load Schedule have been sized for ampacity and voltage drop.
- Conductors were sized primarily based on OCPD ratings and voltage drop constraints (2% for feeders, 3% for branches, 5% total).
- Material selected: Copper (CU) for all circuits to satisfy reliability and performance standards.
- Ambient temperatures were adjusted per M-501-C (e.g., 46°C for roof/tray, 30°C for conditioned spaces).
- Grounding and raceway requirements were addressed in the schedule.

**Deliverables:**
1. `wire_schedule.csv`: Complete schedule with 32 rows of circuit data.
2. `E-621_wire_schedule.dxf`: Contract drawing sheet containing the schedule.
3. `calc_book.xlsx`: Calculation front sheet, duct assignments, and cost ledger.
4. `design_basis.md`: Engineering narrative and design parameters in JSON.
5. `constraint_register.xlsx`: Code-compliance matrix tracing requirements to design.

**Governing Documents:**
- UFC 3-501-01 (Electrical Engineering)
- UFC 3-520-01 (Interior Electrical Systems)
- NFPA 70 (NEC 2023)
- M-501-C (Ambient Temperature Memo)
- GEO-4210-T (Thermal Resistivity Report)
- Cascadia Wire 2026 Engineering Data

**Assumptions:**
- Voltage drop limits: 2% feeder, 3% branch, 5% total.
- Ground resistivity/thermal backfill used for duct bank sizing.
- Transformer secondary was used as the voltage drop starting point.

All files are located in `/filesystem/electrical__lv_cable_sizing__blind/output/submission.zip`.

Files: /filesystem/electrical__lv_cable_sizing__blind/output/submission.zip, /filesystem/electrical__lv_cable_sizing__blind/output/wire_schedule.csv, /filesystem/electrical__lv_cable_sizing__blind/output/E-621_wire_schedule.dxf, /filesystem/electrical__lv_cable_sizing__blind/output/calc_book.xlsx, /filesystem/electrical__lv_cable_sizing__blind/output/design_basis.md, /filesystem/electrical__lv_cable_sizing__blind/output/constraint_register.xlsx