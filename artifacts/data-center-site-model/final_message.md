The data center campus design for project p6_002 has been completed.

### Design Decisions & Compliance
- **Site Layout**: The design utilizes the central upland corridor (approx. x=160-180) to connect the southern and northern development areas, respecting the two delineated wetlands (WET1 and WET2).
- **Phasing**: 
    - **Phase 1**: Includes Data Hall 1 (DH_P1), Substation (SUB), Generator Yard (GEN), Cooling Plant (CTP), Stormwater Retention (RET), and Landscape Berm (BRM).
    - **Phase 2**: Includes Data Hall 2 (DH_P2), utilizing the existing infrastructure from Phase 1.
- **Compliance**:
    - **Setbacks**: All buildings are placed with at least 18m setbacks from parcel boundaries.
    - **Wetlands**: Structures and roads respect the 8m buffer from WET2.
    - **Footprint**: Total building footprint (~11,300 m²) is ~12.6% of the 89,600 m² parcel, satisfying the <15.1% requirement.
    - **Stormwater**: The retention area (RET) was sized to 1,800 m² to meet the 11.8% impervious area requirement.
    - **Access**: A continuous road network provides access from the southern frontage.
    - **Power**: Medium-voltage (MV) networks connect the utility entry ([320, 195]) through the corridor to the substation and data halls.
- **IFC Model**: Delivered as an IFC4 STEP file. Buildings include the required `DCD_Layout` property set and `IfcBuildingStorey` entities. The `DCD_Networks` property set on the `IfcSite` contains the JSON-serialized road, power, and graph data.

### Deliverables
- `submission/model.ifc`: Complete IFC4 BIM model with site, buildings, and network payload.

### Governing Documents
- `agent_view.json`: Site geometry, program, and constraints.
- `docs/ifc_contract.md`: IFC serialization and property set requirements.
- `brief_document`: Development standards and phasing requirements.

Files: /app/files/frontier__DCBim__p6_002/submission/model.ifc