"""Raw driver container qualification for the queued8 protocol."""
from functools import partial
from . import case
from . import queued8 as policy
from .queued_geometry import GEOMETRY

PROFILE = case.CaseProfile(
    GEOMETRY, policy.validate_arrivals, policy.validate_rpc_rows,
    admission_profile=policy.ADMISSION_PROFILE, queued=True,
)
validate_case = partial(case.validate_case, profile=PROFILE)
main = partial(case.main, PROFILE)
