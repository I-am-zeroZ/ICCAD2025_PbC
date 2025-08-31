#!/bin/bash
BUILD_DIR=${1:-build}
rm -rf $BUILD_DIR
cmake . -B $BUILD_DIR -D PYTHON_EXECUTABLE=$(which python3) -D CMAKE_CUDA_ARCHITECTURES=80 -D CMAKE_BUILD_TYPE=Release -D CMAKE_USE_TBB=ON
cmake --build $BUILD_DIR -- -j 8
cmake --build $BUILD_DIR --target install -- -j 8
