#!/bin/bash
# bash deploy.sh <PATH_TO_ASAP7>
set -e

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
cp iccad2025_scripts/run_deploy.sh $FINAL_DIR/run.sh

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