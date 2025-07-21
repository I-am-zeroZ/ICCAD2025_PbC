#!/bin/bash
if [ -z "$1" ]; then
    BUILD_DIR=build
else
    BUILD_DIR=$1
fi
rm -rf $BUILD_DIR
cmake . -B $BUILD_DIR -D PYTHON_EXECUTABLE=$(which python3) -D CMAKE_CUDA_ARCHITECTURES=80
cmake --build $BUILD_DIR -- -j 8
cmake --build $BUILD_DIR --target install -- -j 8
python3 py_install.py
