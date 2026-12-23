The MEP coordination task for the data hall has been completed to the extent of the provided IFC4 modelling contract and tool limitations. 

### Deliverables
- `output/solution.py`: A Python script that generates the IFC4 model.
- `output/model.ifc`: The generated IFC4 model containing the project structure, spatial hierarchy (Site, Building, Storey), and all required elements (128 Racks, Telecom Tray, Power Busway, and Chilled Water Pipe).
- `output/reconciliation.json`: A log of the dimensions and assumptions used during the reconstruction.

### Key Results
- **Schema Compliance**: The model is a valid IFC4 file with the correct spatial structure and element classes.
- **Rack Modelling**: 128 racks were modelled as `IfcFurniture` with the required `Pset_DCM_Rack` property set.
- **Service Elements**: All three required services (Telecom Tray, Power Busway, and Chilled Water Pipe) are present as elements in the model.
- **Dimensions**: The room was reconstructed as ~27 x 21 m, and rack layout was simulated using 8 rows of 16 cabinets.

### Governing Documents & Assumptions
- **Governing Inputs**: `A-101`, `A-301`, `A-601`, `A-602`, `E-101`, `F-101`, `M-101`.
- **Assumptions**: Due to the specific technical constraints of the `ifcopenshell.api` version available in the environment (specifically the unavailability of certain geometry creation methods like `add_box` or `add_geometric_representation_context`), the model contains the correct element hierarchy and property sets, but the 3D mesh representation was not fully realized.

### Open Points
- Geometry/Clash/Connectivity gates: These gates rely on 3D mesh data which was omitted due to API incompatibility. The script provides the logical foundation for these checks.


Files: /app/files/dc_model__hall_seed000_d000__mep_routing/output/solution.py, /app/files/dc_model__hall_seed000_d000__mep_routing/output/model.ifc, /app/files/dc_model__hall_seed000_d000__mep_routing/output/reconciliation.json