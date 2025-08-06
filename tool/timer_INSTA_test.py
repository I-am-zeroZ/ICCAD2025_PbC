import json
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from thirdparty.INSTA import INSTA
from utils import *
from src import Flute, load_dataset, GPUTimer
from main import get_option
import pandas as pd
import numpy as np
from contextlib import redirect_stdout

def main():
    Flute.register(8)
    
    # Read input file
    # dataset = "iccad2015"
    dataset = "iccad2025"
    # Get dirs under data/raw/dataset
    runtime_results = {}
    design_names = os.listdir(f"data/raw/{dataset}/")
    args = get_option()
    logger = setup_logger(args, sys.argv)
    REPEAT = 20
    results = json.load(open("timer_results.json", "r"))
    for design_name in design_names:
        # if design_name == "aes_cipher_top" or design_name == "ariane" or design_name == "ASAP7":
        if design_name != "aes_cipher_top":
            continue
        params = get_design_params.get_single_design_params("data/raw", dataset, design_name)

        data, rawdb, gpdb = load_dataset(args, logger, params)
        device = torch.device(
            "cuda:{}".format(args.gpu) if torch.cuda.is_available() else "cpu"
        )
        data = data.to(device)
        data = data.preprocess()
        print(f"Processing design: {design_name}")
        
        insta = INSTA()
        base = f"data/raw/{dataset}/"
        design_path = os.path.join(base, design_name)
        # print(f"Design path: {design_path}")
        if not os.path.exists(design_path):
            raise FileNotFoundError(f"Design path {design_path} does not exist.")
        # find a folder whose name starts with 'INSTA' under design_path
        insta_inputs_path = None
        for root, dirs, files in os.walk(design_path):
            for dir_name in dirs:
                if dir_name.startswith('INSTA'):
                    insta_inputs_path = os.path.join(root, dir_name)
                    break
            if insta_inputs_path:
                break

        # print(f"Using insta_inputs path: {insta_inputs_path}")
        insta.do_set_insta_path(insta_inputs_path, design_name)
        insta.do_initialization()
        insta.do_diff_propagation(plot=False)
        (-insta.tns).backward()
        insta.do_extract_arc_grads()
        
        # dump the gradients into the log file
        with open('tool/old_INSTA_grads.log', 'w') as f:
            with redirect_stdout(f):
                print("======= Initial grads =======")
                print("net Arc gradients:")
                for arc, grad in insta.netArc_2_riseFallGrads.items():
                    print(f"Arc: {arc}, Gradient: {grad}")
                print("\n")
                    
                # print("cell Arc gradients extracted.")
                for arc, grad in insta.cellArc_2_riseFallGrads.items():
                    print(f"Cell Arc: {arc}, Gradient: {grad}")
                print("\n")
                # print("cell Arc gradients extracted.")
            
                print("Stage gradients:")
                for stage, grad in insta.outPinName_2_stageGrad.items():
                    print(f"Stage: {stage}, Gradient: {grad}")
                print("\n")
        
        
        gputimer = GPUTimer(data, rawdb, gpdb, params, args)
        gputimer.update_timing_eval(data.node_pos)
        
        # calculate the time for data transfer
        st_time = time.time()
        cell_arcs_df, net_arcs_df = gputimer.get_arc_df()
        export_time = time.time() - st_time
        print(f"Time taken to export data: {export_time:.6f} seconds")
        
        # dump the data to csv files
        # cell_arcs_df.to_csv("cell_arcs_2insta.csv", index=False)
        # net_arcs_df.to_csv("net_arcs_2insta.csv", index=False)

        # update INSTA data structure with the new delays
        success = insta.update_placement(cell_arcs_df, net_arcs_df)
        end_time = time.time()
        print(f"Time taken to update INSTA with new delays: {end_time - st_time:.6f} seconds")
        
        if not success:
            print(f"Failed to update INSTA with new delays for design {design_name}.")
            continue
        
        # re-evaluate propagation
        insta.do_diff_propagation(plot=False)
        (-insta.tns).backward()
        insta.do_extract_arc_grads()
        
        # dump the gradients into the log file
        with open('tool/new_INSTA_grads.log', 'w') as f:
            with redirect_stdout(f):
                print("======= Initial grads =======")
                print("net Arc gradients:")
                for arc, grad in insta.netArc_2_riseFallGrads.items():
                    print(f"Arc: {arc}, Gradient: {grad}")
                print("\n")
                    
                # print("cell Arc gradients extracted.")
                for arc, grad in insta.cellArc_2_riseFallGrads.items():
                    print(f"Cell Arc: {arc}, Gradient: {grad}")
                print("\n")
                # print("cell Arc gradients extracted.")
            
                print("Stage gradients:")
                for stage, grad in insta.outPinName_2_stageGrad.items():
                    print(f"Stage: {stage}, Gradient: {grad}")
                print("\n")
            
# run main
__name__ == "__main__" and main()