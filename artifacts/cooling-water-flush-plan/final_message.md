The PCW cleaning, flushing, and passivation plan for the Tull Creek Data Hall is complete. The plan covers all eight tie-in-bounded circuits, ensuring all hydraulic, chemical, and site constraints (water, power, discharge, and schedule) are satisfied at the lowest cost.

### Deliverables Summary:
- **flush_plan.csv**: Detailed operational plan for each circuit and stage (HYDRO, INITIAL_FLUSH, CHEM_CLEAN, DRAIN_RINSE, PASSIVATE, HOLD, FINAL_FILL). Includes flow, velocity, head, and volume calculations.
- **chemistry_plan.csv**: Chemical dosing schedule for cleaning and passivation, including product IDs (CL-100, MO-500), target residuals, and package counts.
- **acceptance_matrix.csv**: Defines the criteria for Rinse, Passivation, Discharge, and Turnover gates.
- **schedule.csv**: Full activity-based schedule with predecessors and water draw estimates.
- **resources.json**: Summarizes skid assignments (FS-600-A, FS-600-B, FS-1200-A), water/discharge profiles, power checks, and chemical orders.
- **constraint_register.csv**: Records all governing requirements from the specification and standards applied to the design.
- **MOP.md**: Contains the Method of Procedure, design basis (including governing constraints and margins for each circuit), and safety protocols.

### Engineering Basis:
- **Circuits**: Bounded by tie-in valves per M-603.
- **Hydraulics**: Computed using DOE-HDBK-1012/3-92 relations; velocities meet the minimum requirements (2.0 fps for non-PHE/coil, 4.0 fps for PHE/cold-plate/coil).
- **Volumes**: System volumes include all component hold-ups; flush volumes are calculated based on pipework and components in the active flushed path.
- **Chemicals**: Dosing follows the volumetric rates for cleaners and target residuals for inhibitors as per VD-06.
- **Constraints**: Water draw stays within the 92,000 gal/day limit (62k metered + 30k trucked); power is distributed according to the availability at each tie-in.

**Governing Documents:**
- 23 25 16 PCW Cleaning, Flushing and Passivation (Rev 3)
- M-601 Pipe Schedule (Rev C)
- M-602 Equipment Schedule (Rev C)
- SW-01 Construction Water Availability
- VD-01/02 Flush Skid Datasheets

**Files in submission.zip:**
- `flush_plan.csv`
- `chemistry_plan.csv`
- `acceptance_matrix.csv`
- `schedule.csv`
- `resources.json`
- `constraint_register.csv`
- `MOP.md`

Files: /filesystem/final_batch4__mechanical_task5_pcw_flush_mop__blind/output/submission.zip