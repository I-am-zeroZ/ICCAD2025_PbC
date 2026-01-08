#!/bin/bash

# --- Configuration ---
CONDA_PATH="/opt/miniconda3"
ENV_NAME="xplace_env"

# Ensure the script exits if any command fails
set -e

echo ">>> Starting Xplace Setup & Build..."

# 1. Activate Conda Environment
# We source conda.sh directly to ensure 'conda activate' works inside the script
if [ -f "$CONDA_PATH/etc/profile.d/conda.sh" ]; then
    source "$CONDA_PATH/etc/profile.d/conda.sh"
else
    echo "Error: Conda not found at $CONDA_PATH"
    exit 1
fi

echo ">>> Activating environment: $ENV_NAME"
conda activate $ENV_NAME

# 2. Clean Up & Dependency Install
echo ">>> Cleaning up conflicting libraries..."
# Remove conflicts and force a clean install of PyTorch 2.0.0
pip uninstall -y nvidia-nccl-cu11 nvidia-nccl-cu12 torchvision torchaudio

echo ">>> Installing PyTorch 2.0.0+cu118 and PyBind11..."
pip install torch==2.0.0+cu118 \
    --index-url https://download.pytorch.org/whl/cu118 \
    --force-reinstall \
    --no-cache-dir
    
# We need standalone pybind11 to patch the broken headers inside PyTorch
pip install pybind11

# 3. Patch PyTorch Headers (The Critical Fix)
echo ">>> Patching PyTorch headers for GCC 12 compatibility..."

# Get paths dynamically using Python to avoid guessing errors
NEW_PYBIND=$(python3 -c "import pybind11; print(pybind11.get_include())")
TORCH_INC=$(python3 -c "from torch.utils import cpp_extension; print(cpp_extension.include_paths()[0])")
BROKEN_PYBIND="$TORCH_INC/pybind11"

# Verify we found the folders
if [ ! -d "$NEW_PYBIND" ] || [ ! -d "$TORCH_INC" ]; then
    echo "CRITICAL ERROR: Could not locate PyBind11 or Torch headers."
    exit 1
fi

# Perform the swap
if [ -d "$BROKEN_PYBIND" ]; then
    if [ ! -d "${BROKEN_PYBIND}_backup" ]; then
        mv "$BROKEN_PYBIND" "${BROKEN_PYBIND}_backup"
        echo "Backed up old PyTorch headers."
    else
        rm -rf "$BROKEN_PYBIND"
        echo "Removed existing broken headers."
    fi
    cp -r "$NEW_PYBIND/pybind11" "$TORCH_INC/"
    echo "Success: PyTorch patched with PyBind11 v2.14."
else
    # If the folder is missing but we just installed torch, something is wrong, 
    # but we check if the patch was already applied manually.
    echo "Warning: Target folder $BROKEN_PYBIND not found. Assuming headers are already patched or moved."
fi

# 4. Set Compiler Environment
echo ">>> Setting compiler to GCC 12..."
export CC=/usr/bin/gcc-12
export CXX=/usr/bin/g++-12
export CUDAHOSTCXX=/usr/bin/g++-12

echo ">>> Setup Complete!"
echo "Run 'source /opt/miniconda3/etc/profile.d/conda.sh && conda activate xplace_env' before building."