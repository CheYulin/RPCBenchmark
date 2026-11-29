import copy
import json
from pathlib import Path
import tempfile
from fixed_case_fixture import create_case
import unittest

from rpcbench.validation.sdk.bounded32 import ADMISSION_PROFILE
from rpcbench.validation.sdk.case import validate_ready as validate_ready_profile

with tempfile.TemporaryDirectory(prefix='bounded-ready-fixture-') as directory:
    case = create_case(Path(directory), mode='off', smoke=True)
    ORIGINAL = json.loads((case['case']/'ready.json').read_text())


def validate_ready(value, metric, arrivals):
    validate_ready_profile(value, metric, arrivals, ADMISSION_PROFILE)


class ReadySchema(unittest.TestCase):
    def setUp(self):
        self.ready = copy.deepcopy(ORIGINAL)
        self.ready['admission_profile'] = copy.deepcopy(ADMISSION_PROFILE)
        self.metric = dict(admission_profile=copy.deepcopy(ADMISSION_PROFILE))
        self.arrivals = dict(profile=dict(admission_profile=copy.deepcopy(ADMISSION_PROFILE)))

    def test_new_producer_shape_qualifies(self):
        validate_ready(self.ready, self.metric, self.arrivals)

    def test_old_ready_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_ready(ORIGINAL, self.metric, self.arrivals)

    def test_boolean_cannot_impersonate_integer(self):
        self.ready['admission_profile']['soft_late_budget_numerator'] = True
        with self.assertRaises(ValueError):
            validate_ready(self.ready, self.metric, self.arrivals)

    def test_profile_protocol_must_match(self):
        self.ready['admission_profile']['protocol'] = 'old-max1ms'
        with self.assertRaises(ValueError):
            validate_ready(self.ready, self.metric, self.arrivals)

    def test_validated_profile_cannot_drift(self):
        self.arrivals['profile']['admission_profile']['owner_period_ns'] -= 1
        with self.assertRaises(ValueError):
            validate_ready(self.ready, self.metric, self.arrivals)


if __name__ == '__main__':
    unittest.main()
