import json
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import *
from src import Flute, load_dataset, GPUTimer
from main import get_option

def main():
    Flute.register(8)
    
    # Read input file
    # dataset = "iccad2015"
    dataset = "iccad2025"
    # Get dirs under data/raw/dataset
    runtime_results = {}
    design_names = os.listdir(f"data/raw/{dataset}")
    args = get_option()
    logger = setup_logger(args, sys.argv)
    REPEAT = 1
    results = json.load(open("timer_results.json", "r"))
    for design_name in design_names:
        if "superblue" not in design_name and "aes" not in design_name:
            continue
        params = get_design_params.get_single_design_params("data/raw", dataset, design_name)

        data, rawdb, gpdb = load_dataset(args, logger, params)
        device = torch.device(
            "cuda:{}".format(args.gpu) if torch.cuda.is_available() else "cpu"
        )
        data = data.to(device)
        data = data.preprocess()

        gputimer = GPUTimer(data, rawdb, gpdb, params, args)
        
        
        # timing analysis for normalized FLUTE RC tree
        st = time.time()
        gputimer.update_timing_eval(data.node_pos)
        # for i in range(REPEAT):
        #     gputimer.update_timing(data.node_pos)
        wns_early, tns_early, wns_late, tns_late = gputimer.report_timing_slack()
        et = time.time()
        time_per_repeat = (et - st) / REPEAT * 1e3
        logger.info("Flute Tree Evaluation wns_early: %.3f, tns_early: %.3f, wns_late: %.3f, tns_late: %.3f" % (wns_early, tns_early, wns_late, tns_late))
        logger.info("Time per repeat: %.3f" % time_per_repeat)
        results[design_name] = {
            "wns_early": wns_early,
            "tns_early": tns_early,
            "wns_late": wns_late,
            "tns_late": tns_late,
            "time_per_repeat": time_per_repeat
        }
    with open("timer_results.json", "w") as f:
        json.dump(results, f, indent=4)
    
# run main
__name__ == "__main__" and main()
