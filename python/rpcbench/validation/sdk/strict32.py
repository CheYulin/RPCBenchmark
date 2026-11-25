"""Compatibility names for the STRICT32 arrival geometry."""
from functools import partial
from . import geometry

GEOMETRY = geometry.STRICT32
SCOPE = GEOMETRY.scope
MAX_NS = geometry.MAX_NS
RATE, CALLERS, LEAD_NS, MAX_LATENESS_NS = (
    geometry.RATE, GEOMETRY.callers, geometry.LEAD_NS, GEOMETRY.reject_lateness_ns,
)
nearest_rank_ns = geometry.nearest_rank_ns
validate_arrivals = partial(geometry.validate_arrivals, geometry=GEOMETRY)
validate_rpc_rows = partial(geometry.validate_rpc_rows, geometry=GEOMETRY)
decide_calibration = geometry.decide_calibration
decide_backend_comparison = geometry.decide_backend_comparison
_integer = geometry._integer
_ratio = geometry._ratio
