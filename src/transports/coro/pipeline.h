#pragma once

namespace rpcbench {
// Run the bounded pipeline adapter. The mixed workload is opt-in at the entry point.
int runPipeline(int argc, char **argv, bool enableMixed);
}  // namespace rpcbench
