#!/bin/bash
# ./run.sh <design_name> <WL_weight, 𝛼 > <power_weight, 𝛽 > <timing_weight, 𝛾 >
DATASET="iccad2025"
if [ $# -ne 4 ]; then
    echo "Usage: $0 <design_name> <WL_weight, 𝛼 > <power_weight, 𝛽 > <timing_weight, 𝛾 >"
    exit 1
fi

DESIGN_NAME=$1
DESIGN_PATH=testcases/$DESIGN_NAME
WL_WEIGHT=$2
POWER_WEIGHT=$3
TIMING_WEIGHT=$4

DIR="data/raw/${DATASET}/${DESIGN_NAME}"

# Copy to desired location
# if DIR exists, remove it
if [ -d "$DIR" ]; then
    rm -rf $DIR
fi
cp -r $DESIGN_PATH $DIR

EXP_ID=${DESIGN_NAME}_eval
# Run ASAP7
./main/main --dataset $DATASET --design_name $DESIGN_NAME --timing_opt True --exp_id $EXP_ID --mixed_size True


cp result/${EXP_ID}/output/placement_${DESIGN_NAME}_dp.def ./${DESIGN_NAME}.sol.def
touch ./${DESIGN_NAME}.sol.changelist
echo "Solution file is copied to: ${DESIGN_NAME}.sol.def"