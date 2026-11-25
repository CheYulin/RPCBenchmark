"""Raw driver container qualification for the owner8 protocol."""
from functools import partial
from . import case
from . import owner8 as policy
from .owner8_geometry import GEOMETRY

PROFILE = case.CaseProfile(
    GEOMETRY, policy.validate_arrivals, policy.validate_rpc_rows,
    admission_profile=policy.ADMISSION_PROFILE, queued=False,
)
validate_case = partial(case.validate_case, profile=PROFILE)
main = partial(case.main, PROFILE)
