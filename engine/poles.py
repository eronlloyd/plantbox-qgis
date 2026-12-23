"""Utility pole detection: a trained model's card, its heatmap, and the points it gives.

A pole model is an ONNX file with a TOML card beside it (``poles.onnx`` and ``poles.toml``, or
``model.toml`` in the same folder), in the form of the ictdesign-models cards with
``task = "keypoints"``. The card says how the model reads imagery::

    [model]
    slug = "utility-poles-aerial"
    version = "0.1"
    task = "keypoints"
    classes = ["pole"]
    input_px = 512     # the square chip it reads
    gsd_m = 0.075      # ground size of one pixel the chips are rendered at, m
    stride_px = 4      # chip pixels per heatmap cell

The model takes chips as float32 ``[n, 3, input_px, input_px]``, red, green and blue from 0 to
1, and gives float32 ``[n, 1, input_px / stride_px, input_px / stride_px]``: for each cell,
how likely the base of a pole (where its shadow starts) is in it. A pole is a cell at least as
high as its eight neighbors (of two equal neighbors, one) and at least the threshold; its point
is the score-weighted middle of those nine cells. Chips overlap, so one pole can be found twice:
points closer than ``merge_m`` are one, the higher scoring.

``card`` and ``merge`` need only Python; ``detect`` needs numpy and onnxruntime, and runs in
the runner's interpreter. Coordinates are meters in a projected system, x east and y north;
pixel coordinates are from a chip's top-left corner, x right and y down, in pixel widths.
"""

from __future__ import annotations

import math
import tomllib
from pathlib import Path

FORMAT = "pole-chips"  # the chip folder a training set is written as (see algorithms.poles)
FORMAT_VERSION = 1
CARD_FIELDS = ("slug", "version", "task", "input_px", "gsd_m", "stride_px")


class ModelError(Exception):
    """A model file or card the plugin can't use."""


def card_path(model: str | Path) -> Path:
    """The card of the ONNX file ``model``: ``<name>.toml`` beside it, else ``model.toml``."""
    model = Path(model)
    for p in (model.with_suffix(".toml"), model.with_name("model.toml")):
        if p.is_file():
            return p
    raise ModelError(f"No card for {model.name}: put {model.with_suffix('.toml').name} or "
                     "model.toml beside it.")  # fmt: skip


def card(model: str | Path) -> dict:
    """The ``[model]`` table of the card of the ONNX file ``model``, checked for what
    detection needs."""
    path = card_path(model)
    try:
        table = tomllib.loads(path.read_text(encoding="utf-8")).get("model", {})
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ModelError(f"Can't read the card {path.name}: {exc}") from exc
    missing = [k for k in CARD_FIELDS if k not in table]
    if missing:
        raise ModelError(f"The card {path.name} lacks {', '.join(missing)}.")
    if table["task"] != "keypoints":
        raise ModelError(f"{table['slug']} is a {table['task']} model, not a keypoint model.")
    if "pole" not in table.get("classes", ["pole"]):
        raise ModelError(f"{table['slug']} does not find poles.")
    size, stride = int(table["input_px"]), int(table["stride_px"])
    if size <= 0 or stride <= 0 or size % stride:
        raise ModelError(f"The card {path.name}: input_px must be a multiple of stride_px.")
    if float(table["gsd_m"]) <= 0:
        raise ModelError(f"The card {path.name}: gsd_m must be more than 0.")
    return table


def peaks(heat, threshold: float, stride: int) -> list[tuple[float, float, float]]:
    """The poles in one heatmap (a 2-D numpy array): ``(x_px, y_px, score)`` on its chip."""
    import numpy as np

    h = np.asarray(heat, dtype=np.float64)
    pad = np.pad(h, 1, constant_values=-np.inf)
    rows, cols = h.shape
    windows = [pad[1 + dy : 1 + dy + rows, 1 + dx : 1 + dx + cols]
               for dy in (-1, 0, 1) for dx in (-1, 0, 1)]  # fmt: skip
    top = np.maximum.reduce(windows)
    out = []
    taken: set[tuple[int, int]] = set()
    found = zip(*np.nonzero((h >= threshold) & (h >= top)), strict=True)
    for r, c in sorted(found, key=lambda rc: (-h[rc], rc)):
        if any((r + dr, c + dc) in taken for dr in (-1, 0, 1) for dc in (-1, 0, 1)):
            continue  # a plateau: one pole across two equal cells
        taken.add((r, c))
        r0, r1, c0, c1 = max(r - 1, 0), min(r + 2, rows), max(c - 1, 0), min(c + 2, cols)
        w = h[r0:r1, c0:c1]
        rr, cc = np.mgrid[r0:r1, c0:c1]
        total = float(w.sum())
        y = float((w * rr).sum()) / total
        x = float((w * cc).sum()) / total
        out.append(((x + 0.5) * stride, (y + 0.5) * stride, float(h[r, c])))
    return out


def merge(points: list[tuple[float, float, float]], merge_m: float):
    """Points (``(x_m, y_m, score)``) with those within ``merge_m`` of a higher scoring one
    left out, highest first (ties by position, so the result does not hang on chip order).

    >>> merge([(0.0, 0.0, 0.9), (1.0, 0.0, 0.8), (3.0, 0.0, 0.7)], 1.5)
    [(0.0, 0.0, 0.9), (3.0, 0.0, 0.7)]
    """
    kept: list[tuple[float, float, float]] = []
    cells: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    size = max(merge_m, 1e-9)
    for p in sorted(points, key=lambda p: (-p[2], p[0], p[1])):
        i, j = math.floor(p[0] / size), math.floor(p[1] / size)
        near = (q for di in (-1, 0, 1) for dj in (-1, 0, 1)
                for q in cells.get((i + di, j + dj), ()))  # fmt: skip
        if any(math.hypot(p[0] - q[0], p[1] - q[1]) < merge_m for q in near):
            continue
        kept.append(p)
        cells.setdefault((i, j), []).append(p)
    return kept


def read_chip(path: str | Path, size: int):
    """A chip the plugin wrote: ``size`` × ``size`` pixels of red, green, blue bytes, row by
    row from the top, as a float32 ``[3, size, size]`` array from 0 to 1."""
    import numpy as np

    raw = np.fromfile(path, dtype=np.uint8)
    if raw.size != size * size * 3:
        raise ModelError(f"The chip {Path(path).name} is not {size} × {size} RGB.")
    return raw.reshape(size, size, 3).transpose(2, 0, 1).astype(np.float32) / 255.0


def detect(request: dict) -> dict:
    """Run a pole model on chips: the runner's ``detect_poles`` task.

    The request names the ONNX file (``model``) and each chip: its file (see ``read_chip``)
    and the meters of its top-left corner (``x0_m``, ``y0_m``); ``threshold`` and
    ``merge_m`` are optional (0.5 and 1.5 m).
    """
    try:
        import numpy as np
        import onnxruntime
    except ImportError as exc:
        need = "Detecting poles needs numpy and onnxruntime in the ictdesign Python"
        fix = "uv pip install numpy onnxruntime"
        raise ModelError(f"{need} ({exc.name} is missing): {fix}") from None
    meta = card(request["model"])
    size, stride, gsd = int(meta["input_px"]), int(meta["stride_px"]), float(meta["gsd_m"])
    threshold = float(request.get("threshold", 0.5))
    merge_m = float(request.get("merge_m", 1.5))
    session = onnxruntime.InferenceSession(
        str(request["model"]), providers=["CPUExecutionProvider"]
    )
    name = session.get_inputs()[0].name
    found = []
    for chip in request.get("chips", ()):
        x = read_chip(chip["path"], size)[np.newaxis]
        heat = session.run(None, {name: x})[0]
        if heat.shape[-2:] != (size // stride, size // stride):
            raise ModelError(f"{meta['slug']} gave a {heat.shape} heatmap; its card says "
                             f"{size // stride} × {size // stride}.")  # fmt: skip
        for px, py, score in peaks(heat[0, 0], threshold, stride):
            found.append((chip["x0_m"] + px * gsd, chip["y0_m"] - py * gsd, score))
    poles = merge(found, merge_m)
    model = f"{meta['slug']} {meta['version']}"
    return {
        "layers": {
            "poles": [
                {
                    "geometry": {"type": "Point", "coordinates": [x, y]},
                    "properties": {
                        "id": f"pole:D-{i}",
                        "score": round(s, 4),
                        "model": meta["slug"],
                        "model_version": str(meta["version"]),
                        "status": "detected",
                    },
                }
                for i, (x, y, s) in enumerate(poles, 1)
            ]  # fmt: skip
        },
        "problems": [],
        "summary": {
            "chips": len(request.get("chips", ())),
            "found": len(found),
            "poles": len(poles),
            "model": model,
        },  # fmt: skip
    }
