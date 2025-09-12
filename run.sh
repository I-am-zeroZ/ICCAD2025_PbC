#!/bin/bash
DATASET="iccad2025"
DIR="data/raw/${DATASET}"
if [ -z "$1" ]; then
    echo "Usage: $0 <path-to-design> <path-to-ASAP7>"
    exit 1
fi

DESIGN_PATH=$1
ASAP7_PATH=$2
# modify the weights here
TIMING_WEIGHT=1.0
POWER_WEIGHT=1.0
HPWL_WEIGHT=1.0
TIMING_INIT_WEIGHT=0.05
DENSITY_WEIGHT=8e-5
TIMING_START_ITER=100


SKIP_GP_HPWL_THRESHOLD=849

# Copy to desired location
# if DIR exists, remove it
if [ -d "$DIR" ]; then
    rm -rf $DIR
fi
mkdir -p $DIR
cp -r $DESIGN_PATH $DIR/
cp -r $ASAP7_PATH $DIR/

DESIGN_NAME=$(basename $DESIGN_PATH)
DENS="0.85"
EXP_ID=${DESIGN_NAME}_eval_${DENS}

# remove the result directory if it exists
if [ -d "result/${EXP_ID}" ]; then
    rm -rf result/${EXP_ID}
fi

# Run ASAP7
python3 main.py --dataset $DATASET --design_name $DESIGN_NAME --timing_opt True --exp_id $EXP_ID --draw_placement  True --write_global_placement True --lr 0.01 --log_freq 100 --target_density $DENS --global_placement True --mixed_size True --timing_freq 1 --noise_ratio 0.0 --init_method incremental --displacement_weight 1e-2 --iccad2025_eval True --iccad2025_eval_tns $TIMING_WEIGHT --iccad2025_eval_power $POWER_WEIGHT --iccad2025_eval_hpwl $HPWL_WEIGHT --macro_fixed True --iccad2025_skip_gp_hpwl_threshold $SKIP_GP_HPWL_THRESHOLD --gate_sizing False --gate_sizing_inplace_changes False --pre_gp_buffering False --gate_sizing_top_k 64 --gate_sizing_timeout 120 --timing_init_weight $TIMING_INIT_WEIGHT --density_weight $DENSITY_WEIGHT --timing_start_iter $TIMING_START_ITER

# TODO: copy back the output file
echo ""
echo ""
echo "========================================================="
echo "Evaluation results are saved in: result/${EXP_ID}/output/placement_${DESIGN_NAME}_dp.def"
echo "========================================================="
echo ""
#python3 update_def.py data/cad/aes_cipher_top/aes_cipher_top.def result/${EXP_ID}/output/placement_aes_cipher_top_dp.pl result/${EXP_ID}/output/placement_aes_cipher_top_dp.def

# Evaluate the output def file using OpenROAD
# navigate to the openroad_eval_script directory
cd data/cad/openRoad_eval_script
export DESIGN_NAME=$DESIGN_NAME
export DENS=$DENS
openroad eval_orig_def.tcl | tee ../../../result/${EXP_ID}/output/openroad_eval.txt
openroad eval_def.tcl | tee ../../../result/${EXP_ID}/output/openroad_eval_after_dp.txt
cd ../../../