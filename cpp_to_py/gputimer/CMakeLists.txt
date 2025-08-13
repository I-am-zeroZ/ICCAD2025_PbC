# Files
file(GLOB_RECURSE SRC_FILES_GT ${CMAKE_CURRENT_SOURCE_DIR}/*.cpp
                                ${CMAKE_CURRENT_SOURCE_DIR}/*.hpp)
file(GLOB_RECURSE SRC_FILES_GT_CUDA ${CMAKE_CURRENT_SOURCE_DIR}/*.cu)

# OpenMP
find_package(OpenMP REQUIRED)

# Flute MP
set(FLUTE_MP_INCLUDE_DIR ${PATH_THIRDPARTY_ROOT}/flute_mp)

if(USE_HIP)
  # Convert CUDA files to HIP files
  set(CUDA_FILES ${SRC_FILES_GT_CUDA})
  set(HIP_FILES "")
  set(CUH_FILES "")
  
  # Find .cuh files in the current directory
  file(GLOB_RECURSE CUH_FILES ${CMAKE_CURRENT_SOURCE_DIR}/*.cuh)
  
  # Use the hipify function from main CMakeLists.txt
  hipify_cuda_files(gt "${CUDA_FILES}" HIP_FILES "${CUH_FILES}" HIPH_FILES)
  
  add_library(gt STATIC ${CMAKE_CURRENT_SOURCE_DIR}/../io_parser/gp/GPDatabase.cpp
                        ${SRC_FILES_GT}
                        ${HIP_FILES}
                        ${FLUTE_MP_INCLUDE_DIR}/flute.cpp
                        )

  set_target_properties(gt PROPERTIES
                        HIP_ARCHITECTURES "${CMAKE_HIP_ARCHITECTURES}"
                        POSITION_INDEPENDENT_CODE ON)

  target_include_directories(gt PRIVATE ${PROJECT_SOURCE_DIR}/cpp_to_py ${TORCH_INCLUDE_DIRS} ${FLUTE_MP_INCLUDE_DIR})
  target_link_libraries(gt PRIVATE torch ${TORCH_PYTHON_LIBRARY} xplace_common OpenMP::OpenMP_CXX pthread hip::device hip::host)
  
  # Make sure hiph files are generated before compiling
  if(HIPH_FILES)
    add_custom_target(gt_hiph_headers DEPENDS ${HIPH_FILES})
    add_dependencies(gt gt_hiph_headers)
  endif()
else()
    # CUDA/CPP GGR Kernel
    add_library(gt STATIC ${CMAKE_CURRENT_SOURCE_DIR}/../io_parser/gp/GPDatabase.cpp
                        ${SRC_FILES_GT}
                        ${SRC_FILES_GT_CUDA}
                        ${FLUTE_MP_INCLUDE_DIR}/flute.cpp
                        )

    set_target_properties(gt PROPERTIES
                        CUDA_RESOLVE_DEVICE_SYMBOLS ON
                        POSITION_INDEPENDENT_CODE ON)

    target_include_directories(gt PRIVATE ${PROJECT_SOURCE_DIR}/cpp_to_py ${TORCH_INCLUDE_DIRS} ${FLUTE_MP_INCLUDE_DIR})
    target_link_libraries(gt PRIVATE torch ${TORCH_PYTHON_LIBRARY} xplace_common io_parser OpenMP::OpenMP_CXX stdc++fs pthread)
    target_compile_options(gt PRIVATE "$<$<COMPILE_LANGUAGE:CUDA>:--extended-lambda>")
endif()
target_compile_options(gt PRIVATE -fPIC)

pybind11_add_module(gputimer MODULE PyBindCppMain.cpp)

target_include_directories(gputimer PRIVATE ${TORCH_INCLUDE_DIRS} ${PROJECT_SOURCE_DIR}/cpp_to_py ${FLUTE_MP_INCLUDE_DIR})
target_link_libraries(gputimer PRIVATE torch ${TORCH_PYTHON_LIBRARY} xplace_common io_parser gt)
target_compile_definitions(gputimer PRIVATE 
                            TORCH_EXTENSION_NAME=gputimer
                            TORCH_VERSION_MAJOR=${TORCH_VERSION_MAJOR}
                            TORCH_VERSION_MINOR=${TORCH_VERSION_MINOR}
                            ENABLE_CUDA=${TORCH_ENABLE_CUDA})

install(TARGETS gputimer DESTINATION ${XPLACE_LIB_DIR})