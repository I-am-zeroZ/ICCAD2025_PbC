#!/bin/bash
# bash iccad2025_scripts/deploy.sh <PATH_TO_ASAP7>
set -e

# Check if script is executed from Xplace directory (not from iccad2025_scripts)
if [ ! -d "iccad2025_scripts" ]; then
    echo "Error: This script must be executed from the Xplace directory (parent of iccad2025_scripts)"
    echo "Usage: bash iccad2025_scripts/deploy.sh <PATH_TO_ASAP7>"
    exit 1
fi

# Check if we're accidentally running from within iccad2025_scripts directory
if [ "$(basename "$(pwd)")" = "iccad2025_scripts" ]; then
    echo "Error: This script should NOT be executed from within the iccad2025_scripts directory"
    echo "Please run from the Xplace directory: bash iccad2025_scripts/deploy.sh <PATH_TO_ASAP7>"
    exit 1
fi

if [ $# -ne 1 ]; then
    echo "Usage: $0 <PATH_TO_ASAP7>"
    exit 1
fi
ASAP7_PATH=$1

# Clean up
FINAL_DIR="solution"
if [ -d "$FINAL_DIR" ]; then
    rm -rf $FINAL_DIR
fi

# Build
pip3 install pyinstaller --force-reinstall > /dev/null 2>&1
python3 py_install.py

# Move dist to solution
mv dist $FINAL_DIR

# Copy run_deploy.sh to solution
cp iccad2025_scripts/run.sh $FINAL_DIR/run.sh

# Copy data
DATASET="iccad2025"
DIR="$FINAL_DIR/data/raw/${DATASET}"
mkdir -p $DIR
cp -r $ASAP7_PATH $DIR/

# Generate setup_environment.sh
echo "echo 'setting up environment...'" > $FINAL_DIR/setup_environment.sh
chmod a+x $FINAL_DIR/setup_environment.sh

# Compress
echo "Compressing..."
tar zcf solution.tar.gz $FINAL_DIR