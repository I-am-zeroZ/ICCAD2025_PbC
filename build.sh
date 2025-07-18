#!/bin/bash
rm -rf build
cmake . -B build -D PYTHON_EXECUTABLE=$(which python3) -D CMAKE_CUDA_ARCHITECTURES=80
cmake --build build -- -j 8
cmake --build build --target install -- -j 8
#python3 py_install.py
