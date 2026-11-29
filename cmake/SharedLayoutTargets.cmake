if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
  message(FATAL_ERROR "The shared-memory layout benchmark requires Linux")
endif()

set(BOOST_HEADERS "" CACHE PATH "Extracted Boost 1.87 root")
set(RPC_LAB_ARROW_INCLUDE "" CACHE PATH "Arrow C++ include directory")
set(RPC_LAB_ARROW_LIBRARY "" CACHE FILEPATH "Arrow C++ shared library")
set(RPC_LAB_FLATBUFFERS_INCLUDE "" CACHE PATH "FlatBuffers C++ include directory")
set(RPC_LAB_FLATC "" CACHE FILEPATH "FlatBuffers C++ schema compiler")
if(NOT EXISTS "${BOOST_HEADERS}/boost/version.hpp")
  message(FATAL_ERROR "Set BOOST_HEADERS to an extracted Boost 1.87.0 tree")
endif()
file(STRINGS "${BOOST_HEADERS}/boost/version.hpp" boost_version REGEX "^#define BOOST_VERSION [0-9]+")
if(NOT boost_version STREQUAL "#define BOOST_VERSION 108700")
  message(FATAL_ERROR "Expected Boost 1.87.0 in BOOST_HEADERS, found '${boost_version}'")
endif()
if(NOT EXISTS "${RPC_LAB_ARROW_INCLUDE}/arrow/api.h" OR
   NOT EXISTS "${RPC_LAB_ARROW_LIBRARY}" OR IS_DIRECTORY "${RPC_LAB_ARROW_LIBRARY}")
  message(FATAL_ERROR "Set RPC_LAB_ARROW_INCLUDE and RPC_LAB_ARROW_LIBRARY to matching Arrow C++ artifacts")
endif()
if(NOT EXISTS "${RPC_LAB_FLATBUFFERS_INCLUDE}/flatbuffers/flatbuffers.h" OR
   NOT EXISTS "${RPC_LAB_FLATC}" OR IS_DIRECTORY "${RPC_LAB_FLATC}")
  message(FATAL_ERROR "Set RPC_LAB_FLATBUFFERS_INCLUDE and RPC_LAB_FLATC to matching FlatBuffers artifacts")
endif()

set(shared_layout_source "${CMAKE_CURRENT_SOURCE_DIR}/src/shared_layout")
set(shared_layout_generated "${CMAKE_CURRENT_BINARY_DIR}/generated/shared_layout")
set(shared_layout_header "${shared_layout_generated}/records_generated.h")
add_custom_command(OUTPUT "${shared_layout_header}"
  COMMAND "${CMAKE_COMMAND}" -E make_directory "${shared_layout_generated}"
  COMMAND "${RPC_LAB_FLATC}" --cpp --gen-mutable -o "${shared_layout_generated}"
          "${shared_layout_source}/records.fbs"
  DEPENDS "${shared_layout_source}/records.fbs" "${RPC_LAB_FLATC}"
  VERBATIM)

add_library(rpc_shared_layout_formats OBJECT
  "${shared_layout_source}/boost_layout.cpp"
  "${shared_layout_source}/arrow_layout.cpp"
  "${shared_layout_source}/flatbuffers_layout.cpp"
  "${shared_layout_header}")
target_include_directories(rpc_shared_layout_formats PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src" "${shared_layout_generated}")
target_include_directories(rpc_shared_layout_formats SYSTEM PRIVATE
  "${BOOST_HEADERS}" "${RPC_LAB_ARROW_INCLUDE}" "${RPC_LAB_FLATBUFFERS_INCLUDE}")
add_executable(rpc_shared_layout "${shared_layout_source}/main.cpp")
add_executable(rpc_shared_layout_workload "${shared_layout_source}/workload.cpp")
foreach(target IN ITEMS rpc_shared_layout rpc_shared_layout_workload)
  target_include_directories(${target} SYSTEM PRIVATE "${BOOST_HEADERS}")
  target_link_libraries(${target} PRIVATE rpc_shared_layout_formats Threads::Threads rt "${RPC_LAB_ARROW_LIBRARY}")
endforeach()

if(BUILD_TESTING)
  foreach(layout IN ITEMS boost-rows boost-columns arrow flatbuffers)
    add_test(NAME shared_layout_${layout}_counters COMMAND rpc_shared_layout "${layout}" 31 0 512)
    add_test(NAME shared_layout_${layout}_records COMMAND rpc_shared_layout "${layout}" 31 64 512)
    set_tests_properties(shared_layout_${layout}_counters shared_layout_${layout}_records
      PROPERTIES LABELS "ST;shared-layout" TIMEOUT 30)
  endforeach()
endif()
