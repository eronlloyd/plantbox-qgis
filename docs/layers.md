# Layer schemas

The layers the PlantBox algorithms write, **schema 1**. They are kept stable so other tools
(the NetBox plugin, PlantBox GeoPackages, scripts) can rely on them: a field is never renamed,
retyped or given a new meaning within a schema; new fields may be added at the end. A change
that breaks that starts schema 2. `tests/test_layers_doc.py` checks that every table below
matches what the algorithms write.

Fields and ids are those of the library's shared FTTH records (`network.pon.records`,
`ictdesign.ftth-records` schema 1, in ictdesign 0.7), which the runner writes as they are.
Names, kinds and units follow the ictdesign library: lengths in meters (`_m`), losses in dB
(`_db`); names such as `FAT-1.04`, `FDH-1/S3` and `OLT-1/5` are the library's. Geometries
are in the parcels' coordinate system.

## FTTH design (`plantbox:ftth`)

### cables (lines)

| Field | Type | Meaning |
|---|---|---|
| id | str | Stable id, `<kind>:<name>` (`cable:F1-1`, `fat:FAT-1.04`, `splice-case:SC-1`), unique within a design |
| name | str | Cable name: `F1-1`, `F2-1`, `D-1.1`, `DR-<parcel>` |
| level | str | `F1`, `F2`, `distribution` or `drop` |
| a | str | Where it starts (central office, splice case, hub or FAT) |
| b | str | Where it ends |
| fibers | int | Fiber count |
| working | int | Working fibers |
| length_m | float | Length with slack, m |
| parent | str | For a distribution cable, the cable it is spliced onto ("" from the hub) |
| fats | str | FATs it serves on its way, space-separated |

### fats (points)

| Field | Type | Meaning |
|---|---|---|
| id | str | Stable id, `<kind>:<name>` (`cable:F1-1`, `fat:FAT-1.04`, `splice-case:SC-1`), unique within a design |
| name | str | Fiber access terminal |
| street | str | Street it stands on |
| fdh | str | Hub that feeds it |
| served | int | Parcels it serves |
| parcels | str | Parcel ids, port 1 on, space-separated |

### fdhs (points)

| Field | Type | Meaning |
|---|---|---|
| id | str | Stable id, `<kind>:<name>` (`cable:F1-1`, `fat:FAT-1.04`, `splice-case:SC-1`), unique within a design |
| name | str | Fiber distribution hub |
| splice_case | str | Splice case its F2 comes from |
| fats | int | FATs it feeds |
| splitters | str | Its splitters, space-separated |

### splice_cases (points)

| Field | Type | Meaning |
|---|---|---|
| id | str | Stable id, `<kind>:<name>` (`cable:F1-1`, `fat:FAT-1.04`, `splice-case:SC-1`), unique within a design |
| name | str | Splice case |
| fdhs | str | Hubs it feeds, space-separated |

### onts (points, at each parcel's centroid)

| Field | Type | Meaning |
|---|---|---|
| id | str | Stable id, `<kind>:<name>` (`cable:F1-1`, `fat:FAT-1.04`, `splice-case:SC-1`), unique within a design |
| name | str | ONT |
| parcel | str | Parcel id |
| address | str | Street address |
| fat | str | FAT that serves it |
| fat_port | int | Its FAT port |
| fdh | str | Its hub |
| splitter | str | Its splitter |
| output | int | Its splitter output |
| olt_port | str | Its OLT port |
| length_m | float | Fiber length from the OLT, m |
| max_loss_db | float | Downstream worst-case loss, dB |
| margin_db | float | Downstream margin over the receiver sensitivity, dB |
| ip | str | Management IPv4 address |
| ip6 | str | Management IPv6 address |
| wan | str | Subscriber gateway's WAN IPv4 address |
| prefix | str | IPv6 prefix delegated to the gateway |

## Sample town (`plantbox:sample`)

### streets (lines)

| Field | Type | Meaning |
|---|---|---|
| name | str | Street name |
| kind | str | `local`, `collector`, `arterial`, `alley`, or `rail` / `creek` (drawn, not followed) |

### parcels (polygons)

| Field | Type | Meaning |
|---|---|---|
| id | str | Parcel id |
| street | str | Street it fronts |
| number | int | House number |
| use | str | `residential`, `commercial`, `industrial` or `central office` |
| address | str | Street address |

### central_office (points)

| Field | Type | Meaning |
|---|---|---|
| name | str | Central office |
