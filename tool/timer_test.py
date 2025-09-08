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
        
        
        # # Dump arc delay with meta 
        def dump_insta_inputs_from_timer(gputimer, design_name):

            # 1. test_all_between_sp_ep_pins.csv
            prop_pins = gputimer.get_all_propagation_pin_names()
            pd.DataFrame({"full_name": sorted(set(prop_pins))}).to_csv(f"test_all_between_sp_ep_pins.csv", index=False)
            print("✅ all_between_sp_ep_pins.csv saved")

            # 2. test_no_timing_pins.csv
            scan_pins = sorted([p for p in prop_pins if ":SI" in p or ":SE" in p])
            pd.DataFrame({"full_name": scan_pins}).to_csv(f"test_no_timing_pins.csv", index=False)
            print("✅ no_timing_pins.csv saved")
            pin_slack = gputimer.timer.report_pin_slack().cpu().numpy()  # shape = [num_pins, 4]
            slack_vector = pin_slack[:, 0]  # 通常抓 column 0 (early rise)

            pin_names = gputimer.pin_names  # List[str] from GPUTimer Python wrapper
            pin2idx = {name: i for i, name in enumerate(pin_names)}  # Create index lookup

            scan_pin_slacks = []
            for p in scan_pins:
                if p in pin2idx:
                    s = slack_vector[pin2idx[p]]
                    if not pd.isna(s) and not np.isnan(s):
                        scan_pin_slacks.append((p, s))

            if scan_pin_slacks:
                best_pin, max_slack = max(scan_pin_slacks, key=lambda x: x[1])
                print(f"✅ Max slack in no_timing_pins: {max_slack:.4f} (at pin: {best_pin})")
            else:
                print("⚠️ No slack value matched for scan pins in pin_slack tensor.")
            # 確保 propagate 過
            gputimer.update_timing_eval(data.node_pos)

            pin_slack = gputimer.timer.report_pin_slack().cpu().numpy()
            pin_names = gputimer.pin_names

            valid_rows = []
            for i, name in enumerate(pin_names):
                vals = pin_slack[i]
                # 檢查都是有效數字才保留
                if np.any(~np.isnan(vals)):
                    valid_rows.append(i)
                    
            slack_df = pd.DataFrame({
                "full_name": [pin_names[i] for i in valid_rows],
                "slack_early_rise": pin_slack[valid_rows, 0],
                "slack_early_fall": pin_slack[valid_rows, 1],
                "slack_late_rise": pin_slack[valid_rows, 2],
                "slack_late_fall": pin_slack[valid_rows, 3],
            })
            slack_df.to_csv(f"{design_name}_test_pin_slack_dump.csv", index=False)
            print(f"✅ Dumped {len(valid_rows)} pins with non-NaN slack.")

            
        

        dump_insta_inputs_from_timer(gputimer, design_name)

        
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
