# Shared by the root build and the standalone historical IPC entry.
if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
  message(FATAL_ERROR "IPC targets need Linux")
endif()

set(BOOST_HEADERS "" CACHE PATH "Extracted Boost 1.87 root")
set(CPP_IPC_SOURCE "" CACHE PATH "Pinned cpp-ipc source")
set(CPP_IPC_LIBRARY "" CACHE FILEPATH "Pinned cpp-ipc build's libipc.a")
foreach(input "${BOOST_HEADERS}/boost/version.hpp" "${CPP_IPC_SOURCE}/include/libipc/ipc.h" "${CPP_IPC_LIBRARY}")
  if(NOT EXISTS "${input}" OR IS_DIRECTORY "${input}")
    message(FATAL_ERROR "Missing IPC dependency '${input}'. Set BOOST_HEADERS, CPP_IPC_SOURCE and CPP_IPC_LIBRARY; see docs/BUILDING.md.")
  endif()
endforeach()
file(STRINGS "${BOOST_HEADERS}/boost/version.hpp" boost_version REGEX "^#define BOOST_VERSION [0-9]+")
if(NOT boost_version STREQUAL "#define BOOST_VERSION 108700")
  message(FATAL_ERROR "Expected Boost 1.87.0 in BOOST_HEADERS, found '${boost_version}'")
endif()
find_package(iceoryx2-cxx CONFIG REQUIRED)

get_filename_component(rpcbench_root "${CMAKE_CURRENT_LIST_DIR}/.." ABSOLUTE)
set(ipc_source "${rpcbench_root}/src/transports/ipc")

add_library(rpc_ipc_boost INTERFACE)
target_include_directories(rpc_ipc_boost SYSTEM INTERFACE "${BOOST_HEADERS}")
target_compile_definitions(rpc_ipc_boost INTERFACE IPC_BOOST)
target_link_libraries(rpc_ipc_boost INTERFACE rt)

add_library(rpc_ipc_cpp INTERFACE)
target_include_directories(rpc_ipc_cpp SYSTEM INTERFACE "${CPP_IPC_SOURCE}/include")
target_compile_definitions(rpc_ipc_cpp INTERFACE IPC_CPP)
target_link_libraries(rpc_ipc_cpp INTERFACE "${CPP_IPC_LIBRARY}" rt)

add_library(rpc_ipc_iox INTERFACE)
target_compile_definitions(rpc_ipc_iox INTERFACE IPC_IOX)
target_link_libraries(rpc_ipc_iox INTERFACE iceoryx2-cxx::static-lib-cxx)

function(rpc_lab_ipc_binary name source family extensions)
  add_executable("${name}" "${ipc_source}/${source}")
  target_link_libraries("${name}" PRIVATE rpc_lab_common Threads::Threads "rpc_ipc_${family}")
  set_target_properties("${name}" PROPERTIES CXX_EXTENSIONS "${extensions}")
endfunction()

# The standalone matrix historically compiled these variants in GNU C++20 mode.
foreach(family boost cpp iox)
  rpc_lab_ipc_binary("ipc-${family}" polling_main.cpp "${family}" ON)
endforeach()
foreach(family boost iox)
  foreach(strategy blocking adaptive)
    rpc_lab_ipc_binary("ipc-${family}-${strategy}" "${strategy}_main.cpp" "${family}" ON)
  endforeach()
endforeach()
rpc_lab_ipc_binary(boost-mq boost_probe_main.cpp boost OFF)
rpc_lab_ipc_binary(cpp-ipc-probe cpp_probe_main.cpp cpp OFF)

if(BUILD_TESTING)
  find_package(Python3 REQUIRED COMPONENTS Interpreter)
  foreach(strategy blocking adaptive)
    add_test(NAME "ipc_${strategy}_lifecycle"
      COMMAND "${Python3_EXECUTABLE}" "${rpcbench_root}/tests/integration/ipc/wait_lifecycle.py"
              "$<TARGET_FILE_DIR:ipc-boost-${strategy}>" --strategy "${strategy}")
    set_tests_properties("ipc_${strategy}_lifecycle" PROPERTIES LABELS ST TIMEOUT 150 RUN_SERIAL TRUE)
  endforeach()
endif()
