#!/bin/bash
set -e
# ./run.sh <design_name> <WL_weight, 𝛼 > <power_weight, 𝛽 > <timing_weight, 𝛾 >
DATASET="iccad2025"
if [ $# -ne 4 ]; then
    echo "Usage: $0 <design_name> <timing_weight, 𝛼 > <power_weight, 𝛽 > <WL_weight, 𝛾 >"
    echo "Default values: 𝛼 = 1.0, 𝛽 = 1.0, 𝛾 = 1.0"
    echo "Example: $0 aes_cipher_top 0.3 1.0 1.0"
fi

if [ $# -lt 1 ]; then
    echo "Usage: $0 <design_name> <timing_weight, 𝛼 > <power_weight, 𝛽 > <WL_weight, 𝛾 >"
    echo "Default values: 𝛼 = 1.0, 𝛽 = 1.0, 𝛾 = 1.0"
    echo "Example: $0 aes_cipher_top 0.3 1.0 1.0"
    exit 1
fi

FILE_DIR=$(dirname $(readlink -f $0))
DESIGN_NAME=${1:-none}
DESIGN_PATH=testcases/$DESIGN_NAME
TIMING_WEIGHT=${2:-1.0}
POWER_WEIGHT=${3:-1.0}
HPWL_WEIGHT=${4:-1.0}

SIZING_TIMEOUT=120
if [ "$DESIGN_NAME" == "ariane" ]; then
    SIZING_TIMEOUT=350
fi

SKIP_GP_HPWL_THRESHOLD=849

SKIP_DESIGN_LIST=("")


DIR="data/raw/${DATASET}/${DESIGN_NAME}"

# Check if the design path exists
if [ ! -d "$FILE_DIR/$DESIGN_PATH" ]; then
    echo "Design path $FILE_DIR/$DESIGN_PATH does not exist"
    exit 1
fi

# Create a symlink to the design path, if the symlink already exists, remove it
if [ -L "$DIR" ]; then
    rm -f $DIR
fi
if [ -d "$DIR" ]; then
    rm -rf $DIR
fi
ln -s $FILE_DIR/$DESIGN_PATH $DIR 

EXP_ID=${DESIGN_NAME}_eval
# Run ASAP7
if [[ " ${SKIP_DESIGN_LIST[@]} " =~ " ${DESIGN_NAME} " ]]; then
    cp testcases/${DESIGN_NAME}/${DESIGN_NAME}.def ./${DESIGN_NAME}.sol.def
    touch ./${DESIGN_NAME}.sol.changelist
else
    ./main/main --dataset $DATASET --design_name $DESIGN_NAME --timing_opt True --exp_id $EXP_ID --timing_freq 1 --noise_ratio 0.0 --init_method incremental --displacement_weight 1e-2 --iccad2025_eval True --iccad2025_eval_tns $TIMING_WEIGHT --iccad2025_eval_power $POWER_WEIGHT --iccad2025_eval_hpwl $HPWL_WEIGHT --iccad2025_skip_gp_hpwl_threshold $SKIP_GP_HPWL_THRESHOLD --macro_fixed True --visualize_optimization False --gate_sizing True --gate_sizing_inplace_changes True --pre_gp_buffering False --gate_sizing_timeout $SIZING_TIMEOUT
    cp result/${EXP_ID}/output/placement_${DESIGN_NAME}_dp.def ./${DESIGN_NAME}.sol.def

    if [ -f "result/${EXP_ID}/output/${DESIGN_NAME}.changelist" ]; then
        cp result/${EXP_ID}/output/${DESIGN_NAME}.changelist ./${DESIGN_NAME}.sol.changelist
    else
        touch ./${DESIGN_NAME}.sol.changelist
    fi
fi


echo "Solution file is copied to: ${DESIGN_NAME}.sol.def"
