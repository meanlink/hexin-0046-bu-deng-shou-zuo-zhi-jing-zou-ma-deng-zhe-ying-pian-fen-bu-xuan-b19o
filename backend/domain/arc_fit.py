from math import sqrt

import numpy as np
from scipy.optimize import nnls

from core.errors import DomainError


def slots(anchor, count):
    return [(anchor + n) % 12 for n in range(count)]


def check_layout(scene, request, stock):
    occupied = set()
    for request_row in request:
        row = stock[request_row.paper_id]
        if scene["rotor_id"] != row["rotor_id"]:
            raise DomainError(409, "A shade strip belongs to another rotor rail")
        use = set(slots(request_row.anchor, len(row["attenuation"])))
        if occupied & use:
            raise DomainError(409, "Paper strips overlap the same physical rotor slot")
        if use & set(scene["bright_windows"]):
            raise DomainError(409, "A shade strip would cover a protected bright window")
        occupied.update(use)


def fit(base, aim, placed):
    design = np.zeros((12, len(placed)))
    for col, paper in enumerate(placed):
        footprint = slots(paper["anchor"], len(paper["attenuation"]))
        design[footprint, col] = paper["attenuation"]
    base = np.array(base, dtype=float)
    weights, residual = nnls(design, base - np.array(aim))
    predicted = base - design @ weights
    rmse = float(residual / sqrt(12))
    feasible = rmse <= 4 and np.all((0.05 <= weights) & (weights <= 1)) and np.min(predicted) >= 0
    return weights.tolist(), predicted.tolist(), rmse, bool(feasible)
