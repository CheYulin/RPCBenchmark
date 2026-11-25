# Functional libraries: leaf modules do not depend on adapters or tests.
add_library(rpc_lab_config STATIC benchmark/config.cpp)
add_library(rpc_lab_measurement STATIC benchmark/measurement.cpp)
add_library(rpc_lab_workload STATIC workload/echo.cpp)
add_library(rpc_lab_runtime STATIC runtime/shutdown.cpp)
add_library(rpc_lab_reporting STATIC reporting/json_report.cpp)
foreach(module config measurement workload runtime reporting)
  target_include_directories(rpc_lab_${module} PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
endforeach()
target_link_libraries(rpc_lab_runtime PUBLIC Threads::Threads)
target_link_libraries(rpc_lab_reporting PUBLIC rpc_lab_config rpc_lab_measurement)
# Preserve the public target used by existing adapters, without compiling lab.cpp.
add_library(rpc_lab_common INTERFACE)
target_link_libraries(rpc_lab_common INTERFACE
  rpc_lab_config rpc_lab_measurement rpc_lab_workload rpc_lab_runtime rpc_lab_reporting)
