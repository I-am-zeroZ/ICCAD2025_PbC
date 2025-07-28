import json
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import *
from src import Flute, load_dataset, GPUTimer
from main import get_option
import pandas as pd
import numpy as np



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
        print(f"Processing design: {design_name}")

        gputimer = GPUTimer(data, rawdb, gpdb, params, args)
        
        # Dump arc delay with metadata to CSV
        print("dumping arc delay with metadata")
        arc_metadata = gputimer.get_arc_delay_with_metadata()  # Call the updated method
        print("extracted arc metadata")
        src_pin_names, sink_pin_names, arc_types, arc_delays, timing_types, timing_senses = arc_metadata
        
        # Convert arc_delays (list of tensors) to CPU and then to lists
        arc_delays_cpu = [tensor.cpu().numpy().tolist() for tensor in arc_delays]
        


        # Create a DataFrame with the additional columns
        arc_delay_df = pd.DataFrame({
            "Source Pin": src_pin_names,
            "Sink Pin": sink_pin_names,
            "Arc Type": arc_types,
            "Arc Delay": arc_delays_cpu,
            "Timing Type": timing_types,
            "Timing Sense": timing_senses
        })

        # Save to CSV
        arc_delay_df.to_csv(f"{design_name}_arc_delay_with_metadata_before.csv", index=False)
        print("arc delay with metadata before dumped")
        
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
        src_pin_names, sink_pin_names, arc_types, arc_delays, timing_types, timing_senses = arc_metadata
        
        # Convert arc_delays (list of tensors) to CPU and then to lists
        arc_delays_cpu = [tensor.cpu().numpy().tolist() for tensor in arc_delays]
        
        # seperate arc_delays_cpu into cell arc delays and wire arc delays
        cell_arc_delays = [delay for delay, arc_type in zip(arc_delays_cpu, arc_types) if arc_type == "cell arc"]
        cell_sink_pin_names = [sink for sink, arc_type in zip(sink_pin_names, arc_types) if arc_type == "cell arc"]
        cell_src_pin_names = [src for src, arc_type in zip(src_pin_names, arc_types) if arc_type == "cell arc"]
        cell_timing_types = [timing for timing, arc_type in zip(timing_types, arc_types) if arc_type == "cell arc"]
        cell_timing_senses = [sense for sense, arc_type in zip(timing_senses, arc_types) if arc_type == "cell arc"]
        
        arc_delay_df = pd.DataFrame({
            "Source Pin": cell_src_pin_names,
            "Sink Pin": cell_sink_pin_names,
            "Arc Delay": cell_arc_delays,
            "Timing Type": cell_timing_types,
            "Timing Sense": cell_timing_senses
        })

        # Save to CSV
        arc_delay_df.to_csv(f"{design_name}_cell_arc_delay_raw.csv", index=False)
        print("cell arc delay with metadata raw dumped")
        
        # filter out those whose timing type isn't combinational, rising_edge, or falling_edge,
        # and whose timing sense isn't positive or negative unate or non_unate
        valid_timing_types = ["combinational", "rising_edge", "falling_edge"]
        valid_timing_senses = ["positive_unate", "negative_unate", "non_unate"]
        filtered_indices = [
            i for i, (timing_type, timing_sense) in enumerate(zip(cell_timing_types, cell_timing_senses))
            if timing_type in valid_timing_types and timing_sense in valid_timing_senses
        ]
        
        cell_arc_delays = [cell_arc_delays[i] for i in filtered_indices]
        cell_sink_pin_names = [cell_sink_pin_names[i] for i in filtered_indices]
        cell_src_pin_names = [cell_src_pin_names[i] for i in filtered_indices]
        cell_timing_types = [cell_timing_types[i] for i in filtered_indices]
        cell_timing_senses = [cell_timing_senses[i] for i in filtered_indices]
        
        # cell_arc_delays = [delay for delay, timing_type in zip(cell_arc_delays, cell_timing_types) if timing_type in valid_timing_types]
        # cell_sink_pin_names = [sink for sink, timing_type in zip(cell_sink_pin_names, cell_timing_types) if timing_type in valid_timing_types]
        # cell_src_pin_names = [src for src, timing_type in zip(cell_src_pin_names, cell_timing_types) if timing_type in valid_timing_types]
        # cell_timing_types = [timing for timing, timing_type in zip(cell_timing_types, cell_timing_types) if timing_type in valid_timing_types]
        # cell_timing_senses = [sense for sense, timing_type in zip(cell_timing_senses, cell_timing_types) if timing_type in valid_timing_types]
        
        # # filter out those whose timing sense isn't positive or negative unate or non_unate
        # #arc_types = [arc_type for arc_type, timing_sense in zip(arc_types, timing_senses) if timing_sense in valid_timing_senses]
        # cell_arc_delays = [delay for delay, timing_sense in zip(cell_arc_delays, cell_timing_senses) if timing_sense in valid_timing_senses]
        # cell_sink_pin_names = [sink for sink, timing_sense in zip(cell_sink_pin_names, cell_timing_senses) if timing_sense in valid_timing_senses]
        # cell_src_pin_names = [src for src, timing_sense in zip(cell_src_pin_names, cell_timing_senses) if timing_sense in valid_timing_senses]
        # cell_timing_types = [timing for timing, timing_sense in zip(cell_timing_types, cell_timing_senses) if timing_sense in valid_timing_senses]
        # cell_timing_senses = [sense for sense, timing_sense in zip(cell_timing_senses, cell_timing_senses) if timing_sense in valid_timing_senses]
        
        # store the duplicated positive unate and negative unate arcs from non_unate arcs
        # for each non_unate arc, create two arcs, one with positive unate and one with negative unate
        # and append them to the arc_types, arc_delays_cpu, sink_pin_names, src_pin_names, and timing_types lists
        
        print(f"src_pin_names: {len(cell_src_pin_names)}")
        print(f"sink_pin_names: {len(cell_sink_pin_names)}")
        print(f"cell_arc_delays: {len(cell_arc_delays)}")
        print(f"cell_timing_types: {len(cell_timing_types)}")
        print(f"cell_timing_senses: {len(cell_timing_senses)}")
        
        arc_delay_df = pd.DataFrame({
            "Source Pin": cell_src_pin_names,
            "Sink Pin": cell_sink_pin_names,
            "Arc Delay": cell_arc_delays,
            "Timing Type": cell_timing_types,
            "Timing Sense": cell_timing_senses
        })

        # Save to CSV
        arc_delay_df.to_csv(f"{design_name}_cell_arc_delay_filtered.csv", index=False)
        print("cell arc delay with metadata filtered dumped")
        
        # deep copy cell_timing_senses
        original_senses = cell_timing_senses.copy()
        non_unate_indices = [i for i, timing_sense in enumerate(cell_timing_senses) if timing_sense == "non_unate" and timing_types[i] == "combinational"]
        for i in non_unate_indices:
            # append the positive unate arc
            # cell_timing_senses.append("positive_unate")
            #arc_types.append(arc_types[i])
            # cell_arc_delays.append(arc_delays_cpu[i])
            # cell_sink_pin_names.append(sink_pin_names[i])
            # cell_src_pin_names.append(src_pin_names[i])
            # cell_timing_types.append(timing_types[i])
            
            # turn it into positive unate
            cell_timing_senses[i] = "positive_unate"
            
            # append the negative unate arc
            cell_timing_senses.append("negative_unate")
            original_senses.append("non_unate")
            
            #arc_types.append(arc_types[i])
            cell_arc_delays.append(cell_arc_delays[i])
            cell_sink_pin_names.append(cell_sink_pin_names[i])
            cell_src_pin_names.append(cell_src_pin_names[i])
            cell_timing_types.append(cell_timing_types[i])
            
        for i in range(len(cell_timing_senses)):
            if cell_timing_types[i] == "rising_edge":
                cell_timing_senses[i] = "rising_edge"
            elif cell_timing_types[i] == "falling_edge":
                cell_timing_senses[i] = "falling_edge"
        
                
        cell_max_delay_rise = []
        cell_max_delay_fall = []
        
        is_late_arr = []
        all_nan_arr = []
        #  mind that each cell arc is split into early and late arcs
        for i in range(len(cell_arc_delays)):
            is_late = np.isnan(cell_arc_delays[i][0]) and np.isnan(cell_arc_delays[i][1]) and np.isnan(cell_arc_delays[i][2]) and np.isnan(cell_arc_delays[i][3])
            # all_nan = is_late and np.isnan(cell_arc_delays[i][4]) and np.isnan(cell_arc_delays[i][5]) and np.isnan(cell_arc_delays[i][6]) and np.isnan(cell_arc_delays[i][7])
            # if all_nan:
            #     all_nan_arr.append("ALL_NAN")
            # else:
            #     all_nan_arr.append("NOT_ALL")
            
            is_late_arr.append(is_late)
            if cell_timing_senses[i] == "positive_unate":
                if is_late:
                    cell_max_delay_rise.append(cell_arc_delays[i][4])
                    cell_max_delay_fall.append(cell_arc_delays[i][7])
                    
                    if np.isnan(cell_arc_delays[i][4]) and np.isnan(cell_arc_delays[i][7]):
                        all_nan_arr.append("ALL_NAN_47")
                    else:
                        all_nan_arr.append("NOT_NAN_47")
                else:
                    cell_max_delay_rise.append(cell_arc_delays[i][0])
                    cell_max_delay_fall.append(cell_arc_delays[i][3])
                    
                    if np.isnan(cell_arc_delays[i][0]) and np.isnan(cell_arc_delays[i][3]):
                        all_nan_arr.append("ALL_NAN_03")
                    else:
                        all_nan_arr.append("NOT_NAN_03")
                    
            elif cell_timing_senses[i] == "negative_unate":
                if is_late:
                    cell_max_delay_rise.append(cell_arc_delays[i][5])
                    cell_max_delay_fall.append(cell_arc_delays[i][6])
                    
                    if np.isnan(cell_arc_delays[i][5]) and np.isnan(cell_arc_delays[i][6]):
                        all_nan_arr.append("ALL_NAN_56")
                    else:
                        all_nan_arr.append("NOT_NAN_56")
                else:
                    cell_max_delay_rise.append(cell_arc_delays[i][1])
                    cell_max_delay_fall.append(cell_arc_delays[i][2])
                    
                    if np.isnan(cell_arc_delays[i][1]) and np.isnan(cell_arc_delays[i][2]):
                        all_nan_arr.append("ALL_NAN_12")
                    else:
                        all_nan_arr.append("NOT_NAN_12")
            elif cell_timing_senses[i] == "rising_edge":
                if is_late:
                    cell_max_delay_rise.append(cell_arc_delays[i][4])
                    cell_max_delay_fall.append(cell_arc_delays[i][5])
                    if np.isnan(cell_arc_delays[i][4]) and np.isnan(cell_arc_delays[i][5]):
                        all_nan_arr.append("ALL_NAN_45")
                    else:
                        all_nan_arr.append("NOT_NAN_45")
                else:
                    cell_max_delay_rise.append(cell_arc_delays[i][0])
                    cell_max_delay_fall.append(cell_arc_delays[i][1])
                    if np.isnan(cell_arc_delays[i][0]) and np.isnan(cell_arc_delays[i][1]):
                        all_nan_arr.append("ALL_NAN_01")
                    else:
                        all_nan_arr.append("NOT_NAN_01")
            elif cell_timing_senses[i] == "falling_edge":
                if is_late:
                    cell_max_delay_rise.append(cell_arc_delays[i][6])
                    cell_max_delay_fall.append(cell_arc_delays[i][7])
                    if np.isnan(cell_arc_delays[i][6]) and np.isnan(cell_arc_delays[i][7]):
                        all_nan_arr.append("ALL_NAN_67")
                    else:
                        all_nan_arr.append("NOT_NAN_67")
                else:
                    cell_max_delay_rise.append(cell_arc_delays[i][2])
                    cell_max_delay_fall.append(cell_arc_delays[i][3])
                    if np.isnan(cell_arc_delays[i][2]) and np.isnan(cell_arc_delays[i][3]):
                        all_nan_arr.append("ALL_NAN_23")
                    else:
                        all_nan_arr.append("NOT_NAN_23")
            else:
                # append INF
                cell_max_delay_rise.append(float('inf'))
                cell_max_delay_fall.append(float('inf'))
                all_nan_arr.append("UNINIT")

        # print array shapes
        print(f"src_pin_names: {len(cell_src_pin_names)}")
        print(f"sink_pin_names: {len(cell_sink_pin_names)}")
        print(f"is_late_arr: {len(is_late_arr)}")
        print(f"all_nan_arr: {len(all_nan_arr)}")
        print(f"original_senses: {len(original_senses)}")
        print(f"cell_timing_senses: {len(cell_timing_senses)}")
        print(f"cell_timing_types: {len(cell_timing_types)}")
        print(f"cell_max_delay_rise: {len(cell_max_delay_rise)}")
        print(f"cell_max_delay_fall: {len(cell_max_delay_fall)}")
        print(f"variation_delay_max_rise.mean: {len(cell_max_delay_rise)}")
        print(f"variation_delay_max_rise.std_dev: {len(cell_max_delay_rise)}")
        print(f"variation_delay_max_fall.mean: {len(cell_max_delay_fall)}")
        print(f"variation_delay_max_fall.std_dev: {len(cell_max_delay_fall)}")
        

        # create a DataFrame with the additional columns
        # "from_pin.full_name","to_pin.full_name",sense,delay_max_rise,delay_max_fall,"variation_delay_max_rise.mean","variation_delay_max_rise.std_dev","variation_delay_max_fall.mean","variation_delay_max_fall.std_dev"
        cell_arcs_delays = pd.DataFrame({
            "from_pin.full_name": cell_src_pin_names,
            "to_pin.full_name": cell_sink_pin_names,
            # "el": is_late_arr,
            # "all_nan": all_nan_arr,
            # "original_sense": original_senses,
            "sense": cell_timing_senses,
            # "timing_type": cell_timing_types,
            "delay_max_rise": cell_max_delay_rise,
            "delay_max_fall": cell_max_delay_fall,
            "variation_delay_max_rise.mean": cell_max_delay_rise,
            "variation_delay_max_rise.std_dev": "UNINIT",
            "variation_delay_max_fall.mean": cell_max_delay_fall,
            "variation_delay_max_fall.std_dev": "UNINIT"
        })
        
        # save cell arcs delays to CSV
        cell_arcs_delays.to_csv(f"{design_name}_cell_arcs_delays.csv", index=False)
        print("cell arcs delays dumped")
        
        wire_arc_delays = [delay for delay, arc_type in zip(arc_delays_cpu, arc_types) if arc_type == "wire arc"]
        wire_sink_pin_names = [sink for sink, arc_type in zip(sink_pin_names, arc_types) if arc_type == "wire arc"]
        wire_src_pin_names = [src for src, arc_type in zip(src_pin_names, arc_types) if arc_type == "wire arc"]
        

        # Create a DataFrame with the additional columns
        # "from_pin.full_name","to_pin.full_name",delay_max_rise,delay_max_fall,"variation_delay_max_rise.mean","variation_delay_max_rise.std_dev","variation_delay_max_fall.mean","variation_delay_max_fall.std_dev"
        net_arcs_delays = pd.DataFrame({
            "from_pin.full_name": wire_src_pin_names,
            "to_pin.full_name": wire_sink_pin_names,
            "delay_max_rise": [max(delay[3],delay[7]) for delay in wire_arc_delays],
            "delay_max_fall": [max(delay[0],delay[4]) for delay in wire_arc_delays],
            "variation_delay_max_rise.mean": [max(delay[3],delay[7]) for delay in wire_arc_delays],
            "variation_delay_max_rise.std_dev": "UNINIT",
            "variation_delay_max_fall.mean": [max(delay[0],delay[4]) for delay in wire_arc_delays],
            "variation_delay_max_fall.std_dev": "UNINIT"
        })
        
        # "from_pin.full_name","to_pin.full_name",sense,delay_max_rise,delay_max_fall,"variation_delay_max_rise.mean","variation_delay_max_rise.std_dev","variation_delay_max_fall.mean","variation_delay_max_fall.std_dev"
        
        # arc_delay_df = pd.DataFrame({
        #     "Source Pin": src_pin_names,
        #     "Sink Pin": sink_pin_names,
        #     "Arc Type": arc_types,
        #     "Arc Delay": arc_delays_cpu
        # })
        
        
        # Save to CSV
        # arc_delay_df.to_csv(f"{design_name}_arc_delay_with_metadata.csv", index=False)
        # print("arc delay with metadata dumped")
        net_arcs_delays.to_csv(f"{design_name}_net_arcs_delays.csv", index=False)
        print("net arcs delays dumped")
        
        #test_all_between_sp_ep_pins.csv
        prop_pins = gputimer.get_all_propagation_pin_names()
        pd.DataFrame({"full_name": sorted(set(prop_pins))}).to_csv(f"{design_name}_all_between_sp_ep_pins.csv", index=False)
        print("✅ all_between_sp_ep_pins.csv saved")

        #test_no_timing_pins.csv
        no_timing_pins = sorted([p for p in prop_pins if ":SI" in p or ":SE" in p])
        pin_slack_tensor = gputimer.timer.report_pin_slack().cpu().numpy()  # (N,4)
        pin_names = gputimer.pin_names  # List[str]
        pin2idx = {name: idx for idx, name in enumerate(pin_names)}

        slack_list = []
        for p in no_timing_pins:
            if p in pin2idx:
                idx = pin2idx[p]
                slack_values = pin_slack_tensor[idx, :] 
                slack_values = slack_values[~np.isnan(slack_values)]
                if slack_values.size > 0:
                    max_slack = float(np.max(slack_values)) 
                else:
                    max_slack = float('nan')
                slack_list.append((p, max_slack))
            else:
                slack_list.append((p, float('nan')))

        df_no_timing_slack = pd.DataFrame(slack_list, columns=["full_name", "max_slack"])
        df_no_timing_slack.to_csv(f"{design_name}_no_timing_pins_with_slack.csv", index=False)
        print(f"✅ {design_name}_test_no_timing_pins_with_slack.csv saved.")

        pin_names = gputimer.pin_names
        valid_rows = []
        for i, name in enumerate(pin_names):
            vals = pin_slack_tensor[i]
            if np.any(~np.isnan(vals)):
                valid_rows.append(i)
                
        slack_df = pd.DataFrame({
            "full_name": [pin_names[i] for i in valid_rows],
            "slack_early_rise": pin_slack_tensor[valid_rows, 0],
            "slack_early_fall": pin_slack_tensor[valid_rows, 1],
            "slack_late_rise": pin_slack_tensor[valid_rows, 2],
            "slack_late_fall": pin_slack_tensor[valid_rows, 3],
        })
        slack_df.to_csv(f"{design_name}_pin_slack_dump.csv", index=False)
        print(f"✅ Dumped {len(valid_rows)} pins with non-NaN slack.")

 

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
