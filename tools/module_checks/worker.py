"""One fresh process per suite prevents selection/build_local module collisions."""
import json
from pathlib import Path
import sys
import unittest


def main():
    root, pattern, output, *extra = sys.argv[1:]
    sys.path[:0] = [root, *extra]
    loader = unittest.TestLoader()
    suite = loader.discover(root, pattern=pattern, top_level_dir=root)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    complete = result.wasSuccessful() and result.testsRun > 0 and not result.skipped
    report = {'status': 'passed' if complete else 'incomplete' if result.wasSuccessful() else 'failed',
              'tests': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
              'skipped': [{'test': str(test), 'reason': reason} for test, reason in result.skipped],
              'expected_failures': len(result.expectedFailures),
              'unexpected_successes': len(result.unexpectedSuccesses)}
    Path(output).write_text(json.dumps(report, indent=2) + '\n')
    return 0 if complete else 1


if __name__ == '__main__':
    sys.exit(main())
