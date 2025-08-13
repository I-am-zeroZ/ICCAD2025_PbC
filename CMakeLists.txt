cmake_minimum_required(VERSION 3.18)

# Detect available GPU backends
option(USE_CUDA "Use CUDA for GPU acceleration" ON)
option(USE_HIP "Use HIP for GPU acceleration" OFF)

# Start with basic project for detection
project(xplace LANGUAGES C CXX)

# Auto-detect GPU backend if both are disabled
if(NOT USE_CUDA AND NOT USE_HIP)
  find_package(CUDAToolkit QUIET)
  find_package(hip QUIET)
  
  if(CUDAToolkit_FOUND)
    set(USE_CUDA ON)
    enable_language(CUDA)
    message(STATUS "Auto-detected CUDA backend")
  elseif(hip_FOUND)
    set(USE_HIP ON)
    enable_language(HIP)
    message(STATUS "Auto-detected HIP backend")
  else()
    message(FATAL_ERROR "No GPU backend found. Install CUDA or ROCm.")
  endif()
elseif(USE_CUDA AND USE_HIP)
  # Ensure only one backend is enabled
  message(FATAL_ERROR "Cannot enable both CUDA and HIP. Choose one.")
elseif(USE_CUDA)
  enable_language(CUDA)
  message(STATUS "Using CUDA backend")
elseif(USE_HIP)
  enable_language(HIP)
  message(STATUS "Using HIP backend")
endif()

if(USE_HIP)
  set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -Wno-error=non-pod-varargs")
endif()

if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
message(STATUS "CMAKE_BUILD_TYPE: ${CMAKE_BUILD_TYPE}")

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

message(STATUS PROJECT_SOURCE_DIR=${PROJECT_SOURCE_DIR})
set(PATH_THIRDPARTY_ROOT ${PROJECT_SOURCE_DIR}/thirdparty)
set(XPLACE_LIB_DIR ${PROJECT_SOURCE_DIR}/cpp_to_py/cpybin)

set(CMAKE_MODULE_PATH ${CMAKE_MODULE_PATH} "${CMAKE_CURRENT_SOURCE_DIR}/cmake")
set(CMAKE_INSTALL_RPATH ${XPLACE_LIB_DIR})

# set _GLIBCXX_USE_CXX11_ABI for torch
if(NOT CMAKE_CXX_ABI)
    set(CMAKE_CXX_ABI 0 CACHE STRING
        "Choose the value for _GLIBCXX_USE_CXX11_ABI, options are: 0|1."
        FORCE)
endif(NOT CMAKE_CXX_ABI)
message(STATUS "CMAKE_CXX_ABI: _GLIBCXX_USE_CXX11_ABI=${CMAKE_CXX_ABI}")
add_definitions(-D_GLIBCXX_USE_CXX11_ABI=${CMAKE_CXX_ABI})

# PyBind11
add_subdirectory(${PATH_THIRDPARTY_ROOT}/pybind11)
message(STATUS "PYTHON_INCLUDE_DIRS: ${PYTHON_INCLUDE_DIRS}")

# Flute
add_subdirectory(${PATH_THIRDPARTY_ROOT}/flute)
message(STATUS "FLUTE_INCLUDE_DIR: ${FLUTE_INCLUDE_DIR}")

# Lemon
set(LEMON_INCLUDE_DIR "${PATH_THIRDPARTY_ROOT}/lemon/include")
set(LEMON_INCLUDE_DIRS "${LEMON_INCLUDE_DIR}")
find_library(LEMON_LIBRARY emon ${PATH_THIRDPARTY_ROOT}/lemon/lib)
set(LEMON_LIBRARIES "${LEMON_LIBRARY}")
message(STATUS "LEMON_INCLUDE_DIRS: ${LEMON_INCLUDE_DIRS}")
message(STATUS "LEMON_LIBRARIES: ${LEMON_LIBRARIES}")

# Cairo
find_package(Cairo)
message(STATUS "CAIRO_INCLUDE_DIRS: ${CAIRO_INCLUDE_DIRS}")
message(STATUS "CAIRO_LIBRARIES: ${CAIRO_LIBRARIES}")


# CUDA
if(USE_CUDA)
  # set cuda arch and nvcc flags
  if (NOT DEFINED CMAKE_CUDA_ARCHITECTURES)
    set(CMAKE_CUDA_ARCHITECTURES 80 86 CACHE STRING "CUDA architectures" FORCE)
  endif()
  message(STATUS "CMAKE_CUDA_ARCHITECTURES: ${CMAKE_CUDA_ARCHITECTURES}")
  find_package(CUDAToolkit REQUIRED)

  # set nvcc flags
  set(CUDA_USE_STATIC_CUDA_RUNTIME OFF)
  set(CMAKE_CUDA17_EXTENSION_COMPILE_OPTION "-std=c++17")
  list(APPEND BASIC_CUDA_FLAGS --compiler-options;-fPIC;-std=c++17)
  list(APPEND BASIC_CUDA_FLAGS --expt-relaxed-constexpr) # suppress warning from pytorch
  message(STATUS "BASIC_CUDA_FLAGS: ${BASIC_CUDA_FLAGS}")
  add_compile_options(
    "$<$<COMPILE_LANGUAGE:CUDA>:${BASIC_CUDA_FLAGS}>"
  )
endif()

# HIP
if(USE_HIP)
  find_package(hip REQUIRED)
  find_package(hiprand REQUIRED)
  message(STATUS "hiprand_INCLUDE_DIR ${hiprand_INCLUDE_DIR}")
  
  # Set HIP architectures if not defined (but don't set CMAKE_HIP_ARCHITECTURES globally)
  if(NOT DEFINED CMAKE_HIP_ARCHITECTURES)
    set(CMAKE_HIP_ARCHITECTURES "gfx90a" CACHE STRING "HIP architectures" FORCE)
  endif()
  message(STATUS "CMAKE_HIP_ARCHITECTURES: ${CMAKE_HIP_ARCHITECTURES}")
  
  # Set HIP flags
  set(CMAKE_HIP_STANDARD 17)
  set(CMAKE_HIP_STANDARD_REQUIRED ON)
  list(APPEND BASIC_HIP_FLAGS -fPIC -std=c++17)
  message(STATUS "BASIC_HIP_FLAGS: ${BASIC_HIP_FLAGS}")
  add_compile_options(
    "$<$<COMPILE_LANGUAGE:HIP>:${BASIC_HIP_FLAGS}>"
  )
  
  # Find hipify-perl for CUDA to HIP conversion
  find_program(HIPIFY_PERL hipify-perl HINTS ${HIP_ROOT_DIR}/bin /opt/rocm/bin)
  if(NOT HIPIFY_PERL)
    message(WARNING "hipify-perl not found. CUDA files will not be automatically converted.")
  else()
    message(STATUS "Found hipify-perl: ${HIPIFY_PERL}")
  endif()
  
  # Function to hipify CUDA files
  function(hipify_cuda_files target_name cuda_files hip_files cuh_files hiph_files)
    if(NOT HIPIFY_PERL)
      return()
    endif()
    
    set(${hip_files} "" PARENT_SCOPE)
    set(${hiph_files} "" PARENT_SCOPE)
    
    # Convert .cu files to .hip
    foreach(cuda_file ${cuda_files})
      # Normalize the path to avoid double slashes
      file(REAL_PATH ${cuda_file} cuda_file_real)
      get_filename_component(cuda_file_name ${cuda_file_real} NAME_WE)
      get_filename_component(cuda_file_dir ${cuda_file_real} DIRECTORY)
      set(hip_file "${cuda_file_dir}/${cuda_file_name}.hip")
      
      add_custom_command(
        OUTPUT ${hip_file}
        COMMAND ${HIPIFY_PERL} ${cuda_file_real} > ${hip_file}.tmp
        COMMAND sed -i "s/#include \"\\([^\"]*\\)\\.cuh\"/#include \"\\1.hiph\"/g" ${hip_file}.tmp
        COMMAND sed -i "s/cuda_runtime\\.h/hip\\/hip_runtime.h/g" ${hip_file}.tmp
        COMMAND sed -i "s/<hiprand\\.h>/<hiprand\\/hiprand.h>/g" ${hip_file}.tmp
        COMMAND sed -i "s/curand\\.h/hiprand\\/hiprand.h/g" ${hip_file}.tmp
        COMMAND sed -i "s/curand_kernel\\.h/hiprand\\/hiprand_kernel.h/g" ${hip_file}.tmp
        COMMAND ${CMAKE_COMMAND} -E rename ${hip_file}.tmp ${hip_file}
        DEPENDS ${cuda_file_real}
        COMMENT "Converting ${cuda_file} to HIP"
        VERBATIM
      )
      
      list(APPEND hip_files_local ${hip_file})
    endforeach()
    
    # Convert .cuh files to .hiph
    foreach(cuh_file ${cuh_files})
      # Normalize the path to avoid double slashes
      file(REAL_PATH ${cuh_file} cuh_file_real)
      get_filename_component(cuh_file_name ${cuh_file_real} NAME_WE)
      get_filename_component(cuh_file_dir ${cuh_file_real} DIRECTORY)
      set(hiph_file "${cuh_file_dir}/${cuh_file_name}.hiph")
      
      add_custom_command(
        OUTPUT ${hiph_file}
        COMMAND ${HIPIFY_PERL} ${cuh_file_real} > ${hiph_file}.tmp
        COMMAND sed -i "s/cuda_runtime\\.h/hip\\/hip_runtime.h/g" ${hiph_file}.tmp
        COMMAND sed -i "s/#include \"\\([^\"]*\\)\\.cuh\"/#include \"\\1.hiph\"/g" ${hiph_file}.tmp
        COMMAND sed -i "s/curand\\.h/hiprand\\/hiprand.h/g" ${hiph_file}.tmp
        COMMAND sed -i "s/curand_kernel\\.h/hiprand\\/hiprand_kernel.h/g" ${hiph_file}.tmp
        COMMAND ${CMAKE_COMMAND} -E rename ${hiph_file}.tmp ${hiph_file}
        DEPENDS ${cuh_file_real}
        COMMENT "Converting ${cuh_file} to HIP header"
        VERBATIM
      )
      
      list(APPEND hiph_files_local ${hiph_file})
    endforeach()
    
    set(${hip_files} ${hip_files_local} PARENT_SCOPE)
    set(${hiph_files} ${hiph_files_local} PARENT_SCOPE)
  endfunction()
endif()

# Torch
execute_process(COMMAND ${PYTHON_EXECUTABLE} -c 
  "import torch; print(torch.__path__[0]); print(int(torch.cuda.is_available())); print(torch.__version__);" 
  OUTPUT_VARIABLE TORCH_OUTPUT OUTPUT_STRIP_TRAILING_WHITESPACE)
string(REPLACE "\n" ";" TORCH_OUTPUT_LIST ${TORCH_OUTPUT})
list(GET TORCH_OUTPUT_LIST 0 TORCH_INSTALL_PREFIX)
list(GET TORCH_OUTPUT_LIST 1 TORCH_ENABLE_GPU)
list(GET TORCH_OUTPUT_LIST 2 TORCH_VERSION)
string(REPLACE "." ";" TORCH_VERSION_LIST ${TORCH_VERSION})
list(GET TORCH_VERSION_LIST 0 TORCH_VERSION_MAJOR)
list(GET TORCH_VERSION_LIST 1 TORCH_VERSION_MINOR)
message(STATUS TORCH_INSTALL_PREFIX=${TORCH_INSTALL_PREFIX})
message(STATUS TORCH_VERSION=${TORCH_VERSION_MAJOR}.${TORCH_VERSION_MINOR})
message(STATUS TORCH_ENABLE_GPU=${TORCH_ENABLE_GPU})

if (NOT TORCH_ENABLE_GPU)
  if(USE_CUDA)
    message(FATAL_ERROR "Xplace requires Torch-CUDA support for CUDA backend, but torch.cuda.is_available() is False." )
  elseif(USE_HIP)
    message(FATAL_ERROR "Xplace requires Torch-ROCm support for HIP backend, but torch.cuda.is_available() is False." )
  endif()
endif()

# Set TORCH_ENABLE_CUDA for backward compatibility
set(TORCH_ENABLE_CUDA ${TORCH_ENABLE_GPU})

# set torch lib
add_library(torch STATIC IMPORTED)
find_library(TORCH_PYTHON_LIBRARY torch_python PATHS "${TORCH_INSTALL_PREFIX}/lib" REQUIRED)
find_library(TORCH_LIBRARY torch PATHS "${TORCH_INSTALL_PREFIX}/lib" REQUIRED)
find_library(C10_LIBRARY c10 PATHS "${TORCH_INSTALL_PREFIX}/lib" REQUIRED)
find_library(TORCH_CPU_LIBRARY torch_cpu PATHS "${TORCH_INSTALL_PREFIX}/lib" REQUIRED)

set(LINK_LIBS ${C10_LIBRARY} ${TORCH_CPU_LIBRARY})

if (USE_CUDA AND TORCH_ENABLE_GPU)
  find_library(C10_CUDA_LIBRARY c10_cuda PATHS "${TORCH_INSTALL_PREFIX}/lib")
  find_library(TORCH_CUDA_LIBRARY torch_cuda PATHS "${TORCH_INSTALL_PREFIX}/lib")
  set(LINK_LIBS ${LINK_LIBS}
    ${C10_CUDA_LIBRARY}
    ${TORCH_CUDA_LIBRARY})
elseif(USE_HIP AND TORCH_ENABLE_GPU)
  find_library(C10_HIP_LIBRARY c10_hip PATHS "${TORCH_INSTALL_PREFIX}/lib")
  find_library(TORCH_HIP_LIBRARY torch_hip PATHS "${TORCH_INSTALL_PREFIX}/lib")
  if(C10_HIP_LIBRARY AND TORCH_HIP_LIBRARY)
    set(LINK_LIBS ${LINK_LIBS}
      ${C10_HIP_LIBRARY}
      ${TORCH_HIP_LIBRARY})
  else()
    # Fallback to CUDA libraries for ROCm PyTorch (some versions use cuda naming)
    find_library(C10_CUDA_LIBRARY c10_cuda PATHS "${TORCH_INSTALL_PREFIX}/lib")
    find_library(TORCH_CUDA_LIBRARY torch_cuda PATHS "${TORCH_INSTALL_PREFIX}/lib")
    set(LINK_LIBS ${LINK_LIBS}
      ${C10_CUDA_LIBRARY}
      ${TORCH_CUDA_LIBRARY})
  endif()
endif()

# set torch include
if (EXISTS ${TORCH_INSTALL_PREFIX}/include)
  set(TORCH_HEADER_PREFIX ${TORCH_INSTALL_PREFIX}/include)
endif()
set(TORCH_INCLUDE_DIRS
  ${PYTHON_INCLUDE_DIRS} ${TORCH_HEADER_PREFIX} ${TORCH_HEADER_PREFIX}/torch/csrc/api/include)
message(STATUS TORCH_INCLUDE_DIRS=${TORCH_INCLUDE_DIRS})

# set torch target
# adapt from https://github.com/limbo018/DREAMPlace/blob/master/cmake/TorchExtension.cmake
set_target_properties(torch PROPERTIES
  IMPORTED_LOCATION "${TORCH_LIBRARY}"
  INTERFACE_INCLUDE_DIRECTORIES "${TORCH_INCLUDE_DIRS}"
  INTERFACE_LINK_LIBRARIES "${LINK_LIBS}"
  INTERFACE_COMPILE_OPTIONS "-D_GLIBCXX_USE_CXX11_ABI=${CMAKE_CXX_ABI}"
  )

function(add_pytorch_extension target_name)
  set(multiValueArgs EXTRA_INCLUDE_DIRS EXTRA_LINK_LIBRARIES EXTRA_DEFINITIONS)
  cmake_parse_arguments(ARG "" "" "${multiValueArgs}" ${ARGN})
  
  if (USE_CUDA AND TORCH_ENABLE_GPU)
    # Handle CUDA files
    set(CUDA_SRCS "${ARG_UNPARSED_ARGUMENTS}")
    list(FILTER CUDA_SRCS INCLUDE REGEX ".*cu$")
    if (CUDA_SRCS)
      add_library(${target_name}_cuda_tmp STATIC ${CUDA_SRCS})
      target_include_directories(${target_name}_cuda_tmp PRIVATE ${ARG_EXTRA_INCLUDE_DIRS} ${TORCH_INCLUDE_DIRS})
      target_link_libraries(${target_name}_cuda_tmp ${ARG_EXTRA_LINK_LIBRARIES} ${TORCH_LIBRARY})
      target_compile_definitions(${target_name}_cuda_tmp PRIVATE 
        TORCH_EXTENSION_NAME=${target_name}
        TORCH_VERSION_MAJOR=${TORCH_VERSION_MAJOR}
        TORCH_VERSION_MINOR=${TORCH_VERSION_MINOR}
        ENABLE_CUDA=${TORCH_ENABLE_GPU}
        ${ARG_EXTRA_DEFINITIONS})
      set_target_properties(${target_name}_cuda_tmp PROPERTIES 
        POSITION_INDEPENDENT_CODE ON
        CXX_VISIBILITY_PRESET "hidden"
        CUDA_VISIBILITY_PRESET "hidden"
        )
    endif()
    # Filter out CUDA files from main target
    list(FILTER ARG_UNPARSED_ARGUMENTS EXCLUDE REGEX ".*cu$")
    
  elseif(USE_HIP AND TORCH_ENABLE_GPU)
    # Handle CUDA files by converting them to HIP
    set(CUDA_SRCS "${ARG_UNPARSED_ARGUMENTS}")
    list(FILTER CUDA_SRCS INCLUDE REGEX ".*cu$")
    
    # Find associated .cuh files in the same directory
    set(CUH_SRCS "")
    foreach(cuda_file ${CUDA_SRCS})
      get_filename_component(cuda_dir ${cuda_file} DIRECTORY)
      file(GLOB cuh_files_in_dir "${cuda_dir}/*.cuh")
      list(APPEND CUH_SRCS ${cuh_files_in_dir})
    endforeach()
    list(REMOVE_DUPLICATES CUH_SRCS)
    
    if (CUDA_SRCS OR CUH_SRCS)
      # Convert CUDA files to HIP
      hipify_cuda_files(${target_name} "${CUDA_SRCS}" HIP_SRCS "${CUH_SRCS}" HIPH_SRCS)
      
      if(HIP_SRCS)
        add_library(${target_name}_hip_tmp STATIC ${HIP_SRCS})
        
        # Set HIP architectures for this specific target
        set_target_properties(${target_name}_hip_tmp PROPERTIES 
          HIP_ARCHITECTURES "${CMAKE_HIP_ARCHITECTURES}"
          POSITION_INDEPENDENT_CODE ON
          CXX_VISIBILITY_PRESET "hidden"
          HIP_VISIBILITY_PRESET "hidden"
        )
        
        target_include_directories(${target_name}_hip_tmp PRIVATE ${ARG_EXTRA_INCLUDE_DIRS} ${TORCH_INCLUDE_DIRS} ${hiprand_INCLUDE_DIR} ${hiprand_INCLUDE_DIR}/hiprand)
        target_link_libraries(${target_name}_hip_tmp ${ARG_EXTRA_LINK_LIBRARIES} ${TORCH_LIBRARY} hip::host hip::device)
        if(TARGET hiprand)
          target_link_libraries(${target_name}_hip_tmp hiprand)
        endif()
        target_compile_definitions(${target_name}_hip_tmp PRIVATE 
          TORCH_EXTENSION_NAME=${target_name}
          TORCH_VERSION_MAJOR=${TORCH_VERSION_MAJOR}
          TORCH_VERSION_MINOR=${TORCH_VERSION_MINOR}
          ENABLE_CUDA=${TORCH_ENABLE_GPU}  # Keep ENABLE_CUDA for compatibility
          USE_HIP=1
          ${ARG_EXTRA_DEFINITIONS})
        
        # Make sure hiph files are generated before compiling hip files
        if(HIPH_SRCS)
          add_dependencies(${target_name}_hip_tmp ${target_name}_hiph_headers)
          add_custom_target(${target_name}_hiph_headers DEPENDS ${HIPH_SRCS})
        endif()
      endif()
    endif()
    # Filter out CUDA files from main target
    list(FILTER ARG_UNPARSED_ARGUMENTS EXCLUDE REGEX ".*cu$")
  endif()
  
  # Create main pybind11 module
  pybind11_add_module(${target_name} MODULE ${ARG_UNPARSED_ARGUMENTS})
  target_include_directories(${target_name} PRIVATE ${ARG_EXTRA_INCLUDE_DIRS} ${TORCH_INCLUDE_DIRS})
  
  # Link libraries based on backend
  if (USE_CUDA AND TORCH_ENABLE_GPU AND CUDA_SRCS)
    target_link_libraries(${target_name} PRIVATE ${target_name}_cuda_tmp ${ARG_EXTRA_LINK_LIBRARIES} torch ${TORCH_PYTHON_LIBRARY})
  elseif(USE_HIP AND TORCH_ENABLE_GPU AND HIP_SRCS)
    target_link_libraries(${target_name} PRIVATE ${target_name}_hip_tmp ${ARG_EXTRA_LINK_LIBRARIES} torch ${TORCH_PYTHON_LIBRARY})
    if(TARGET hiprand)
      target_link_libraries(${target_name} hiprand)
    endif()
  else()
    target_link_libraries(${target_name} PRIVATE ${ARG_EXTRA_LINK_LIBRARIES} torch ${TORCH_PYTHON_LIBRARY})
  endif()
  
  target_compile_definitions(${target_name} PRIVATE 
    TORCH_EXTENSION_NAME=${target_name}
    TORCH_VERSION_MAJOR=${TORCH_VERSION_MAJOR}
    TORCH_VERSION_MINOR=${TORCH_VERSION_MINOR}
    ENABLE_CUDA=${TORCH_ENABLE_GPU}
    $<$<BOOL:${USE_HIP}>:USE_HIP=1>
    ${ARG_EXTRA_DEFINITIONS})
endfunction()

# add targets
add_subdirectory(cpp_to_py)