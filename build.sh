#!/bin/bash
rm -rf build
# ENABLE DEBUGGING
cmake . -B build -D PYTHON_EXECUTABLE=$(which python3) -D CMAKE_CUDA_ARCHITECTURES=80 #-D CMAKE_BUILD_TYPE=Debug
cmake --build build -- -j 8
cmake --build build --target install -- -j 8
