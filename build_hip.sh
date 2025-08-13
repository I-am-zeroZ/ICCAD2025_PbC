#!/bin/bash

# Build script for HIP backend
# This script forces HIP usage even if CUDA is available

echo "Building Xplace with HIP backend..."

# Clean previous build
rm -rf build

# Configure with HIP forced and specific architecture
cmake . -B build \
    -D PYTHON_EXECUTABLE=$(which python3) \
    -D USE_CUDA=OFF \
    -D USE_HIP=ON \
    -DCAIRO_LIBRARIES=$HOME/.usr/lib64/libcairo.so -DCAIRO_INCLUDE_DIRS=$HOME/.usr/include/cairo \
    -D CMAKE_HIP_ARCHITECTURES="gfx90a;gfx942" \
    -D HIP_PATH="${HIP_PATH:-/opt/rocm}"

if [ $? -ne 0 ]; then
    echo "CMake configuration failed!"
    exit 1
fi

echo "Configuration complete. Starting build..."

# Build the project
cmake --build build -- -j 8

if [ $? -ne 0 ]; then
    echo "Build failed!"
    exit 1
fi

echo "Build complete. Installing..."

# Install the built modules
cmake --build build --target install -- -j 8

if [ $? -ne 0 ]; then
    echo "Installation failed!"
    exit 1
fi

echo "Installation complete. HIP build finished successfully!"

