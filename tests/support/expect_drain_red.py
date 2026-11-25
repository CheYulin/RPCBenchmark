"""Require the expected semantic failures of the fake-context control."""
import subprocess
import sys

proc = subprocess.run(sys.argv[1:], capture_output=True, text=True, timeout=3, check=False)
print(proc.stdout, end="")
print(proc.stderr, end="", file=sys.stderr)
expected_failures = {
    "FAIL done is not queued followup drained",
    "FAIL empty ready queue is not outstanding work drained",
    "FAIL stopped flag is not cancellation",
    "FAIL natural empty work accepted",
}
lines = proc.stdout.splitlines()
if proc.returncode != 1 or set(x for x in lines if x.startswith("FAIL ")) != expected_failures or "checks=5 failures=4" not in lines:
    raise SystemExit("The negative drain control did not fail its expected contracts")
