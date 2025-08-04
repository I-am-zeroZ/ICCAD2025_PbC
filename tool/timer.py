
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import *
from src import Flute, load_dataset, GPUTimer
from main import get_option
import json

def main():
    Flute.register(8)
    
    # Read input file
    dataset = "iccad2015"
    # Get dirs under data/raw/dataset
    runtime_results = {}
    design_names = os.listdir(f"data/raw/{dataset}")
    for design_name in design_names:
        if "superblue" not in design_name and "aes" not in design_name:
            continue
        params = get_design_params.get_single_design_params("data/raw", dataset, design_name)

        args = get_option()
        logger = setup_logger(args, sys.argv)
        data, rawdb, gpdb = load_dataset(args, logger, params)
        device = torch.device(
            "cuda:{}".format(args.gpu) if torch.cuda.is_available() else "cpu"
        )
        data = data.to(device)
        data = data.preprocess()

        gputimer = GPUTimer(data, rawdb, gpdb, params, args)
        
        # timing analysis for extracted RC network
        # gputimer.timer.read_spef(params["spef"])
        # gputimer.update_timing_spef()
        # wns_early, tns_early, wns_late, tns_late = gputimer.report_timing_slack()
        # logger.info("SPEf evaluation: wns_early: %.3f, tns_early: %.3f, wns_late: %.3f, tns_late: %.3f" % (wns_early, tns_early, wns_late, tns_late))
        
        # timing analysis for normalized FLUTE RC tree
        NUM_ROUNDS = 100
        gputimer.update_timing_eval(data.node_pos)
        
        st_time = time.time()
        for i in range(NUM_ROUNDS):
            gputimer.update_timing(data.node_pos)
            wns_early, tns_early, wns_late, tns_late = gputimer.report_timing_slack()
        end_time = time.time()
        logger.info("Flute Tree Evaluation wns_early: %.3f, tns_early: %.3f, wns_late: %.3f, tns_late: %.3f" % (wns_early, tns_early, wns_late, tns_late))
        t = ((end_time - st_time) / NUM_ROUNDS * 1000)
        logger.info("Flute Tree Evaluation time: %.3f (ms)" % t)
        runtime_results[design_name] = t
        
    # Save runtime results to json
    with open("runtime_results.json", "w") as f:
        json.dump(runtime_results, f)
    print("\n\n")
    print(runtime_results)
        
    
# run main
__name__ == "__main__" and main()
