"""Decode a `/heatmap` body (ARCHITECTURE §3.5) the way the browser's worker will.

Written from the contract, not from the encoder, so a test that decodes a response checks
the bytes on the wire: little-endian typed arrays in `[layer][hour][node]` order.
"""

import base64
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

LAYERS = ("overall", "wind", "rain", "snow")
VARIABLES = ("wind", "gust", "rain", "snow")
UNKNOWN = 5
MISSING = -32768


@dataclass(frozen=True)
class Decoded:
    step_deg: float
    nodes: list[tuple[int, int]]  # global lattice (i, j) of each node, in payload order
    levels: npt.NDArray[np.uint8]  # [layer][hour][node]
    values: npt.NDArray[np.int16]  # [variable][hour][node]

    def node(self, lat: float, lon: float) -> int:
        """Payload index of the node at `(lat, lon)`."""
        i, j = round((lat - 24.0) / self.step_deg), round((lon + 125.0) / self.step_deg)
        return self.nodes.index((i, j))

    def position(self, n: int) -> tuple[float, float]:
        i, j = self.nodes[n]
        return 24.0 + i * self.step_deg, -125.0 + j * self.step_deg

    def level(self, layer: str, hour: int, n: int) -> int:
        return int(self.levels[LAYERS.index(layer), hour, n])

    def value(self, variable: str, hour: int, n: int) -> int:
        return int(self.values[VARIABLES.index(variable), hour, n])


def _array(text: str, dtype: str) -> npt.NDArray[Any]:
    return np.frombuffer(base64.b64decode(text, validate=True), dtype=dtype)


def decode(body: dict[str, Any]) -> Decoded:
    lattice = body["lattice"]
    assert (lattice["lat0"], lattice["lon0"]) == (24.0, -125.0)
    local = _array(body["nodes"], "<u2")
    n, hours = len(local), len(body["hours"])
    assert body["coverage"]["nodes"] == n
    return Decoded(
        step_deg=lattice["step_deg"],
        nodes=[
            (
                lattice["i_min"] + int(k) // lattice["cols"],
                lattice["j_min"] + int(k) % lattice["cols"],
            )
            for k in local
        ],
        levels=_array(body["levels"], "u1").reshape(len(LAYERS), hours, n),
        values=_array(body["values"], "<i2").reshape(len(VARIABLES), hours, n),
    )
