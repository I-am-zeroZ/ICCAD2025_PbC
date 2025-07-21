import json
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import *
from src import Flute, load_dataset, GPUTimer
from main import get_option
import pandas as pd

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
        
        # Dump arc delay with metadata to CSV
        print("dumping arc delay with metadata")
        arc_metadata = gputimer.get_arc_delay_with_metadata()  # Call the updated method
        src_pin_names, sink_pin_names, arc_types, arc_delays = arc_metadata
        
        # Convert arc_delays (list of tensors) to CPU and then to lists
        arc_delays_cpu = [tensor.cpu().numpy().tolist() for tensor in arc_delays]

        # Create a DataFrame with the additional columns
        arc_delay_df = pd.DataFrame({
            "Source Pin": src_pin_names,
            "Sink Pin": sink_pin_names,
            "Arc Type": arc_types,
            "Arc Delay": arc_delays_cpu
        })

        # Save to CSV
        arc_delay_df.to_csv(f"{design_name}_arc_delay_with_metadata_before.csv", index=False)
        print("arc delay with metadata dumped")
        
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
        
        # Dump arc delay with metadata to CSV
        print("dumping arc delay with metadata")
        arc_metadata = gputimer.get_arc_delay_with_metadata()  # Call the updated method
        src_pin_names, sink_pin_names, arc_types, arc_delays = arc_metadata
        
        # Convert arc_delays (list of tensors) to CPU and then to lists
        arc_delays_cpu = [tensor.cpu().numpy().tolist() for tensor in arc_delays]

        # Create a DataFrame with the additional columns
        arc_delay_df = pd.DataFrame({
            "Source Pin": src_pin_names,
            "Sink Pin": sink_pin_names,
            "Arc Type": arc_types,
            "Arc Delay": arc_delays_cpu
        })

        # Save to CSV
        arc_delay_df.to_csv(f"{design_name}_arc_delay_with_metadata.csv", index=False)
        print("arc delay with metadata dumped")
        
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
