# Files
file(GLOB_RECURSE SRC_FILES_DP ${CMAKE_CURRENT_SOURCE_DIR}/check/*.cpp
                               ${CMAKE_CURRENT_SOURCE_DIR}/dp/*.cpp
                               ${CMAKE_CURRENT_SOURCE_DIR}/db/*.cpp
                               ${CMAKE_CURRENT_SOURCE_DIR}/lg/*.cpp)
file(GLOB_RECURSE SRC_FILES_DP_CUDA ${CMAKE_CURRENT_SOURCE_DIR}/*.cu)

# OpenMP
find_package(OpenMP REQUIRED)

# CUDA/HIP DP Kernel
if(USE_CUDA)
  add_library(dp STATIC ${CMAKE_CURRENT_SOURCE_DIR}/../io_parser/gp/GPDatabase.cpp
                        ${SRC_FILES_DP}
                        ${SRC_FILES_DP_CUDA})

  set_target_properties(dp PROPERTIES
                        CUDA_RESOLVE_DEVICE_SYMBOLS ON
                        POSITION_INDEPENDENT_CODE ON)

  target_include_directories(dp PRIVATE ${TORCH_INCLUDE_DIRS} ${PROJECT_SOURCE_DIR}/cpp_to_py)
  target_link_libraries(dp PRIVATE torch ${TORCH_PYTHON_LIBRARY} xplace_common OpenMP::OpenMP_CXX pthread CUDA::curand)
elseif(USE_HIP)
  # Convert CUDA files to HIP files
  set(CUDA_FILES ${SRC_FILES_DP_CUDA})
  set(HIP_FILES "")
  set(CUH_FILES "")
  
  # Find .cuh files in the current directory
  file(GLOB_RECURSE CUH_FILES ${CMAKE_CURRENT_SOURCE_DIR}/*.cuh)
  
  # Use the hipify function from main CMakeLists.txt
  hipify_cuda_files(dp "${CUDA_FILES}" HIP_FILES "${CUH_FILES}" HIPH_FILES)
  
  add_library(dp STATIC ${CMAKE_CURRENT_SOURCE_DIR}/../io_parser/gp/GPDatabase.cpp
                        ${SRC_FILES_DP}
                        ${HIP_FILES})

  set_target_properties(dp PROPERTIES
                        HIP_ARCHITECTURES "${CMAKE_HIP_ARCHITECTURES}"
                        POSITION_INDEPENDENT_CODE ON)

  target_include_directories(dp PRIVATE ${TORCH_INCLUDE_DIRS} ${PROJECT_SOURCE_DIR}/cpp_to_py)
  target_link_libraries(dp PRIVATE torch ${TORCH_PYTHON_LIBRARY} xplace_common OpenMP::OpenMP_CXX pthread hip::device hip::host)
  
  # Link hiprand if available
  if(TARGET hiprand)
    target_link_libraries(dp PRIVATE hiprand)
  endif()
  
  # Make sure hiph files are generated before compiling
  if(HIPH_FILES)
    add_custom_target(dp_hiph_headers DEPENDS ${HIPH_FILES})
    add_dependencies(dp dp_hiph_headers)
  endif()
else()
  # CPU-only fallback (if neither CUDA nor HIP)
  add_library(dp STATIC ${CMAKE_CURRENT_SOURCE_DIR}/../io_parser/gp/GPDatabase.cpp
                        ${SRC_FILES_DP})

  set_target_properties(dp PROPERTIES
                        POSITION_INDEPENDENT_CODE ON)

  target_include_directories(dp PRIVATE ${TORCH_INCLUDE_DIRS} ${PROJECT_SOURCE_DIR}/cpp_to_py ${hiprand_INCLUDE_DIR} ${hiprand_INCLUDE_DIR}/hiprand)
  target_link_libraries(dp PRIVATE torch ${TORCH_PYTHON_LIBRARY} xplace_common OpenMP::OpenMP_CXX pthread)
endif()
target_compile_options(dp PRIVATE -fPIC)

pybind11_add_module(gpudp MODULE PyBindCppMain.cpp)

target_include_directories(gpudp PRIVATE ${TORCH_INCLUDE_DIRS} ${PROJECT_SOURCE_DIR}/cpp_to_py)
target_link_libraries(gpudp PRIVATE torch ${TORCH_PYTHON_LIBRARY} xplace_common io_parser dp)
target_compile_definitions(gpudp PRIVATE 
                            TORCH_EXTENSION_NAME=gpudp
                            TORCH_VERSION_MAJOR=${TORCH_VERSION_MAJOR}
                            TORCH_VERSION_MINOR=${TORCH_VERSION_MINOR}
                            ENABLE_CUDA=${TORCH_ENABLE_GPU}
                            $<$<BOOL:${USE_HIP}>:USE_HIP=1>)

install(TARGETS gpudp DESTINATION ${XPLACE_LIB_DIR})
