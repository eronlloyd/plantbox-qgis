# Layer schemas

The layers the plugin's algorithms write, **schema 1**. They are kept stable so other tools
(the NetBox plugin, PlantBox GeoPackages, scripts) can rely on them: a field is never renamed,
retyped or given a new meaning within a schema; new fields may be added at the end. A change
that breaks that starts schema 2. `tests/test_layers_doc.py` checks that every table below
matches what the algorithms write.

Fields and ids are those of the library's shared outside plant records
(`cabling.osp_records`, `ictdesign.osp-records` schema 1, in ictdesign 0.7), which the runner
writes as they are. Names, kinds and units follow the library: lengths in meters (`_m`),
losses in dB (`_db`); names such as `FAT-1.04`, `FDH-1/S3` and `OLT-1/5` are the library's.
Geometries are in the parcels' coordinate system.

## FTTH design (`ictdesign:ftth`)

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

## Sample town (`ictdesign:sample`)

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

## Utility poles (`ictdesign:detect_poles`)

### poles (points)

| Field | Type | Meaning |
|---|---|---|
| id | str | `pole:D-<n>`, numbered by score from 1 within one run |
| score | float | The model's score for the point, 0 to 1 (not a probability) |
| model | str | The model's slug, from its card (`utility-poles-aerial`) |
| model_version | str | The model's version, from its card |
| status | str | `detected`; set it to `accepted`, `rejected` or `moved` when you review it |

A point is the pole's base, where its shadow starts, in the area's coordinate system (an
orthophoto puts the top close above it). Add a
pole the model missed as a new point with status `accepted`.

## Training folder (`ictdesign:pole_chips`)

Not a layer: a folder the training code in ictdesign-models reads, **pole-chips version 1**.
`chips/<column>_<row>.png` are the chips, numbered on a grid of the area's coordinate system
(column east, row south of its origin), so a place keeps its name from run to run. `labels.json`
holds:

| Key | Meaning |
|---|---|
| format, version | `pole-chips`, `1` |
| crs | The area's coordinate system |
| gsd_m | Ground size of a pixel, m |
| size_px | Chip width and height, pixels |
| producer | `ictdesign.dev` |
| chips | One entry per chip: `file`, `x0_m` and `y0_m` (its top-left corner, m), `poles` and `not_poles` (pixels from the top-left, x right and y down) |

A chip holds every point inside it: `poles` are those accepted, moved or with no status, and
`not_poles` those rejected, which training uses as places that are not poles. The imagery is
yours, so the folder stays on your machine; a model trained on it is private.
