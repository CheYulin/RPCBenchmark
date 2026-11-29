# Fixed-owner unit fixtures

These five C++ groups test arrival-loop state, fixed-owner planning, the
non-divisible phase-end boundary, Session ownership/capacity, and immutable mode
capture. The [source bindings](https://github.com/CheYulin/RPCBenchmark/blob/6b615b542b83397eb25548c844fe7eb5f270fec4/repro/fixed-owner-sdk-rpc/tests/unit/source-bindings.json) record the exact hashes of the copied sources.

[provider/](../../../../tests/unit/sdk/provider-contracts/provider/) is an isolated fake SDK capture provider and a public-header anchor.
It exists only for these unit executables. It does not implement KVClient
Get/Set, start a Worker, exercise a real SDK RPC path, or establish performance,
calibration, or RPC30 qualification. Never link this provider or anchor into a
production driver or runtime image.

From the repository root, run `python3 experiments/fixed-owner-sdk-rpc/build_unit.py --help` for the compiler, SDK-header and output arguments. C++ compilation/execution requires Linux and C++20. Each executed
unit group has an eight-second deadline; `--build-only` reports tests as not run.
