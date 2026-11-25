find_package(Python3 REQUIRED COMPONENTS Interpreter)

add_executable(rpc_histogram_test tests/unit/benchmark/histogram_test.cpp)
target_link_libraries(rpc_histogram_test PRIVATE rpc_lab_measurement)
target_compile_options(rpc_histogram_test PRIVATE -UNDEBUG)
add_test(NAME rpc_histogram_test COMMAND rpc_histogram_test)
add_executable(rpc_core_contract_test tests/unit/benchmark/core_contract_test.cpp)
target_link_libraries(rpc_core_contract_test PRIVATE rpc_lab_common)
target_compile_options(rpc_core_contract_test PRIVATE -UNDEBUG)
add_test(NAME rpc_core_contract_test COMMAND rpc_core_contract_test)
add_test(NAME rpc_result_contracts COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/unit/validation/pipeline_counters_test.py")
set_tests_properties(rpc_histogram_test rpc_core_contract_test rpc_result_contracts PROPERTIES LABELS UT)
foreach(adapter rpc_brpc rpc_coro)
  if(TARGET ${adapter})
    add_test(NAME ${adapter}_smoke
      COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/rpc/smoke.py"
              "$<TARGET_FILE:${adapter}>")
    set_tests_properties(${adapter}_smoke PROPERTIES LABELS ST TIMEOUT 25)
  endif()
endforeach()
if(TARGET rpc_coro)
  add_test(NAME rpc_coro_pooled_smoke
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/rpc/smoke.py"
            "$<TARGET_FILE:rpc_coro>" --handler-workers 4)
  set_tests_properties(rpc_coro_pooled_smoke PROPERTIES LABELS ST TIMEOUT 25)
endif()
if(TARGET rpc_coro_caller_io)
  add_executable(rpc_caller_io_drain_test tests/unit/execution/caller_io_drain_test.cpp)
  target_include_directories(rpc_caller_io_drain_test PRIVATE src)
  add_executable(rpc_caller_io_drain_negative tests/unit/execution/caller_io_drain_test.cpp)
  target_compile_definitions(rpc_caller_io_drain_negative PRIVATE RPC_LAB_DRAIN_NEGATIVE=1)
  add_executable(rpc_caller_io_asio_test tests/integration/execution/caller_io_asio_test.cpp)
  target_include_directories(rpc_caller_io_asio_test PRIVATE src)
  target_include_directories(rpc_caller_io_asio_test SYSTEM PRIVATE
    "${lab_ylt_upstream_SOURCE_DIR}/include/ylt/thirdparty"
    "${lab_ylt_upstream_SOURCE_DIR}/include/ylt/standalone")
  target_link_libraries(rpc_caller_io_asio_test PRIVATE Threads::Threads)
  add_test(NAME rpc_caller_io_drain COMMAND rpc_caller_io_drain_test)
  add_test(NAME rpc_caller_io_drain_negative
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/support/expect_drain_red.py"
            "$<TARGET_FILE:rpc_caller_io_drain_negative>")
  add_test(NAME rpc_caller_io_asio COMMAND rpc_caller_io_asio_test)
  set_tests_properties(rpc_caller_io_drain rpc_caller_io_drain_negative PROPERTIES LABELS UT TIMEOUT 5)
  set_tests_properties(rpc_caller_io_asio PROPERTIES LABELS ST TIMEOUT 5)
  if(TARGET rpc_coro_pipeline)
    add_test(NAME rpc_caller_io_lifecycle
      COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/rpc/caller_io_smoke.py"
              "$<TARGET_FILE:rpc_coro_caller_io>" "$<TARGET_FILE:rpc_coro_pipeline>")
    set_tests_properties(rpc_caller_io_lifecycle PROPERTIES LABELS ST TIMEOUT 35)
  endif()
endif()
if(TARGET rpc_coro_mixed)
  add_test(NAME rpc_coro_mixed_smoke
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/rpc/mixed_smoke.py"
            "$<TARGET_FILE:rpc_coro_mixed>")
  set_tests_properties(rpc_coro_mixed_smoke PROPERTIES LABELS ST TIMEOUT 20)
endif()
if(TARGET rpc_coro_pipeline)
  add_test(NAME rpc_coro_pipeline_checks
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/rpc/pipeline_smoke.py"
            "$<TARGET_FILE:rpc_coro_pipeline>")
  set_tests_properties(rpc_coro_pipeline_checks PROPERTIES LABELS ST TIMEOUT 20)
  add_test(NAME rpc_coro_pipeline_lifecycle
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/integration/rpc/pipeline_lifecycle.py"
            "$<TARGET_FILE:rpc_coro_pipeline>")
  set_tests_properties(rpc_coro_pipeline_lifecycle PROPERTIES LABELS ST TIMEOUT 40)
endif()
