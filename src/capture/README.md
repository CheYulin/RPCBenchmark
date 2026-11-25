# Capture modules

| Location | Responsibility |
|---|---|
| `abi/capture_abi.h` | Versioned C ABI2 tables, records and layout. |
| `abi/capture_observe.h` | Private SDK observation interface. |
| `core/capture.cpp` | Capture lifecycle, caller-owned storage and publication. |
| `client/capture_helper.{h,cpp}` | SDK image identity and per-caller capture sessions. |

Compile the core once into the capture-enabled SDK provider. Include `src/capture/abi` for the ABI and `src/capture/client` for the optional SDK client. The client's build also requires the DataSystem SDK headers and `libdl`. The SDK executable uses the provider table through its loaded SDK image. Linking another core into that executable changes TLS ownership.

Legacy capture core paths forward to this module. The `repro/ds-latency30` copies remain fixed because finite/fixed/owner8 SDK staging checks their SHA256 before patching. The copied client source and ABI match those staged bytes at migration.

Run the capture suite on Linux with GNU11:

```sh
CC=/usr/bin/gcc CXX=/usr/bin/g++ python3 tests/integration/capture/run_dso.py --out results/capture-dso-new
```

The suite compiles the C header and validates TLS and ABI behavior across fixture DSOs. Runtime observer controllers live in `python/rpcbench/observe`. Their BPF C sources live in `src/observe/bpf`. Wire decoding, ledger joins and offline analysis live in `python/rpcbench/analysis`. See the [capture validation report](../../docs/benchmark/full-refactor-20261125/CAPTURE.md) for the tests and their scope.
