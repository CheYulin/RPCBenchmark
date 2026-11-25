include(FetchContent)

set(RPC_LAB_BRPC_ARCHIVE "https://archive.apache.org/dist/brpc/1.15.0/apache-brpc-1.15.0-src.tar.gz"
    CACHE STRING "Local path or URL of the exact Apache bRPC 1.15.0 release archive")
set(RPC_LAB_YLT_ARCHIVE "https://codeload.github.com/alibaba/yalantinglibs/tar.gz/45c6463c0afbcc46262e373effa30635be3846a0"
    CACHE STRING "Local path or URL of the exact Mooncake-pinned yaLanTingLibs archive")
set(RPC_LAB_BRPC_ROOT "" CACHE PATH "Optional prefix of an already-built, shared bRPC 1.15.0 install")

if(RPC_LAB_BUILD_BRPC)
  find_package(Protobuf REQUIRED)
  if(RPC_LAB_BRPC_ROOT)
    find_path(RPC_LAB_BRPC_HEADERS brpc/channel.h
              PATHS "${RPC_LAB_BRPC_ROOT}/include" NO_DEFAULT_PATH REQUIRED)
    find_file(RPC_LAB_BRPC_SHARED libbrpc.so
              PATHS "${RPC_LAB_BRPC_ROOT}/lib" "${RPC_LAB_BRPC_ROOT}/lib64"
                    "${RPC_LAB_BRPC_ROOT}/lib/${CMAKE_LIBRARY_ARCHITECTURE}"
              NO_DEFAULT_PATH REQUIRED)
    add_library(lab_brpc_shared SHARED IMPORTED)
    set_target_properties(lab_brpc_shared PROPERTIES IMPORTED_LOCATION "${RPC_LAB_BRPC_SHARED}")
  else()
    set(BUILD_SHARED_LIBS ON CACHE BOOL "Build shared bRPC" FORCE)
    set(BUILD_BRPC_TOOLS OFF CACHE BOOL "Build bRPC tools" FORCE)
    set(BUILD_UNIT_TESTS OFF CACHE BOOL "Build bRPC tests" FORCE)
    set(WITH_DEBUG_SYMBOLS OFF CACHE BOOL "Build bRPC with debug symbols" FORCE)
    FetchContent_Declare(lab_brpc_upstream
      URL "${RPC_LAB_BRPC_ARCHIVE}"
      URL_HASH SHA256=0bc8c2aee810c96e6c77886f828fbfdf32ae353ce997eb46f2772c0088010c35)
    FetchContent_MakeAvailable(lab_brpc_upstream)
    add_library(lab_brpc_shared ALIAS brpc-shared)
    set(RPC_LAB_BRPC_HEADERS "${lab_brpc_upstream_SOURCE_DIR}/src"
                            "${lab_brpc_upstream_BINARY_DIR}")
  endif()
  protobuf_generate_cpp(ECHO_PROTO_SOURCES ECHO_PROTO_HEADERS src/echo.proto)
  add_executable(rpc_brpc src/transports/brpc/echo_main.cpp ${ECHO_PROTO_SOURCES})
  target_include_directories(rpc_brpc PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
  target_include_directories(rpc_brpc SYSTEM PRIVATE ${RPC_LAB_BRPC_HEADERS})
  target_link_libraries(rpc_brpc PRIVATE rpc_lab_common lab_brpc_shared protobuf::libprotobuf)
endif()

if(RPC_LAB_BUILD_CORO)
  FetchContent_Declare(lab_ylt_upstream
    URL "${RPC_LAB_YLT_ARCHIVE}"
    URL_HASH SHA256=baa6b5c9ffcc0af8252742bba8f0fb9c6d37387c13b2ff5b26d29c6aaff6ee37
    SOURCE_SUBDIR include)
  FetchContent_MakeAvailable(lab_ylt_upstream)
  set(rpc_lab_ylt_includes
      "${lab_ylt_upstream_SOURCE_DIR}/include"
      "${lab_ylt_upstream_SOURCE_DIR}/include/ylt/thirdparty"
      "${lab_ylt_upstream_SOURCE_DIR}/include/ylt/standalone")
  add_executable(rpc_coro src/transports/coro/echo_main.cpp)
  target_include_directories(rpc_coro SYSTEM PRIVATE ${rpc_lab_ylt_includes})
  target_link_libraries(rpc_coro PRIVATE rpc_lab_common)
  if(RPC_LAB_BUILD_CALLER_IO_EXPERIMENT)
    add_executable(rpc_coro_caller_io src/transports/coro/caller_owned_main.cpp)
    target_include_directories(rpc_coro_caller_io SYSTEM PRIVATE ${rpc_lab_ylt_includes})
    target_link_libraries(rpc_coro_caller_io PRIVATE rpc_lab_common)
  endif()
  if(RPC_LAB_BUILD_PIPELINE_EXPERIMENT)
    add_library(rpc_pipeline STATIC src/transports/coro/pipeline.cpp)
    target_include_directories(rpc_pipeline SYSTEM PRIVATE ${rpc_lab_ylt_includes})
    target_link_libraries(rpc_pipeline PRIVATE rpc_lab_common)
    add_executable(rpc_coro_pipeline src/transports/coro/pipeline_main.cpp)
    target_link_libraries(rpc_coro_pipeline PRIVATE rpc_pipeline)
    add_executable(rpc_coro_mixed src/transports/coro/mixed_main.cpp)
    target_link_libraries(rpc_coro_mixed PRIVATE rpc_pipeline)
  endif()
endif()
