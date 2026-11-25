"""Raw driver container qualification for the strict32 protocol."""
from functools import partial
from . import case
from . import strict32 as policy
from .strict32 import GEOMETRY

PROFILE = case.CaseProfile(
    GEOMETRY, policy.validate_arrivals, policy.validate_rpc_rows,
    admission_profile=None, queued=False,
)
validate_case = partial(case.validate_case, profile=PROFILE)
main = partial(case.main, PROFILE)
