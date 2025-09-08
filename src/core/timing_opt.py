import torch
import os
import numpy as np
from cpp_to_py import gputimer, wirelength_timing_cuda
from src.param_scheduler import MetricRecorder
from utils import *
import polars as pl
import numpy as np

class GPUTimer():
    """
    GPU Timer wrapper for timing analysis and optimization.
    
    This class wraps the C++ gputimer functionality and provides
    Python APIs for timing analysis, including gate sizing support
    through commit_update_cell_timing_data() and update_timing_luts_for_cell_change().
    """
    def __init__(self, data, rawdb, gpdb, params, args):
        self.metrics = [
            "wns",
            "tns",
        ]
        self.recorder = MetricRecorder(**{m: [] for m in self.metrics})
        
        self.data = data
        self.net_names = data.net_names
        self.pin_names = data.pin_names
        
        self.microns = data.microns
        self.wire_resistance_per_micron = args.wire_resistance_per_micron
        self.wire_capacitance_per_micron = args.wire_capacitance_per_micron

        self.node_size = data.node_size.detach().clone()
        node_lpos = data.node_pos.detach() - self.node_size / 2
        self.pin_rel_lpos = data.pin_rel_lpos.detach() + data.pin_size / 2

        die_info = data.die_info
        xl, xh, yl, yh = die_info.cpu().numpy()

        self.mov_lhs, self.mov_rhs = data.movable_index
        fix_lhs, fix_rhs = data.fixed_connected_index
        num_movable_nodes = self.mov_rhs - self.mov_lhs
        self.fix_conn_node_lpos = node_lpos[fix_lhs:fix_rhs]
        self.conn_node_lpos = torch.cat([
            node_lpos[self.mov_lhs:self.mov_rhs], self.fix_conn_node_lpos
        ], dim=0)

        scale_factor = 1.0 / data.site_width
        self.node_weight = data.node_special_type == 2
        
        self.timing_raw_db = gputimer.create_timing_rawdb(
            self.conn_node_lpos,
            data.node_size,
            self.pin_rel_lpos,
            data.pin_id2node_id,
            data.pin_id2net_id.int(),
            data.node2pin_list,
            data.node2pin_list_end,
            data.hyperedge_list.int(),
            data.hyperedge_list_end.int(),
            data.net_mask,
            num_movable_nodes,
            scale_factor,
            self.microns,
            self.wire_resistance_per_micron,
            self.wire_capacitance_per_micron
        )
        
        self.timer = gputimer.create_gputimer(params, rawdb, gpdb, self.timing_raw_db)
        
        ## Timing optimization
        self.timer.init()
        self.timer.levelize()
        self.pin_slack = torch.zeros(data.num_pins, dtype=torch.float32, device=data.device)
        self.timing_pin_weight = torch.ones(data.num_pins, dtype=torch.float32, device=data.device)
        self.history_x = None
        
        self.tns_record = []
        self.wns_record = []
        self.wns_max = []
        self.delay_K_max = []
        self.delay_1_max = []
        self.w_2 = None
        self.w_1 = None
        self.a_1 = None
        self.decay = args.decay_factor
        self.decay_boost = args.decay_boost
        self.init_alpha = 1.05
        self.beta = 0
        self.alpha = torch.ones(data.num_pins, dtype=torch.float32, device=data.device) * self.init_alpha
        self.global_weight = 1

        self.target_wns = 0
        
    def get_arc_delay_with_metadata(self):
        return self.timer.get_arc_delay_with_metadata()
    
    def get_arc_df(self):
        """Accelerated version of get_arc_df using vectorized operations"""
        
        # Get metadata once
        arc_metadata = self.get_arc_delay_with_metadata()
        src_pin_names, sink_pin_names, arc_types, arc_delays, timing_types, timing_senses = arc_metadata
        
        # Convert to numpy arrays for vectorized operations
        arc_types_arr = np.array(arc_types)
        timing_types_arr = np.array(timing_types)
        timing_senses_arr = np.array(timing_senses)
        
        # Convert arc_delays tensors to numpy arrays efficiently
        arc_delays_np = np.stack([tensor.cpu().numpy() for tensor in arc_delays])
        
        # === CELL ARCS PROCESSING ===
        # Vectorized filtering for cell arcs
        cell_mask = arc_types_arr == "cell arc"
        cell_indices = np.where(cell_mask)[0]
        
        if len(cell_indices) > 0:
            # Extract cell arc data using vectorized indexing
            cell_arc_delays = arc_delays_np[cell_indices]
            cell_src_names = [src_pin_names[i] for i in cell_indices]
            cell_sink_names = [sink_pin_names[i] for i in cell_indices]
            cell_timing_types = timing_types_arr[cell_indices]
            cell_timing_senses = timing_senses_arr[cell_indices]
            
            # Vectorized validity check
            valid_timing_types = {"combinational", "rising_edge", "falling_edge"}
            valid_timing_senses = {"positive_unate", "negative_unate", "non_unate"}
            
            timing_type_mask = np.array([t in valid_timing_types for t in cell_timing_types])
            timing_sense_mask = np.array([s in valid_timing_senses for s in cell_timing_senses])
            valid_mask = timing_type_mask & timing_sense_mask
            
            if np.any(valid_mask):
                # Apply validity filter
                valid_indices = np.where(valid_mask)[0]
                cell_arc_delays = cell_arc_delays[valid_indices]
                cell_src_names = [cell_src_names[i] for i in valid_indices]
                cell_sink_names = [cell_sink_names[i] for i in valid_indices]
                cell_timing_types = cell_timing_types[valid_indices]
                cell_timing_senses = cell_timing_senses[valid_indices].copy()
                
                # Handle non_unate expansion efficiently
                non_unate_mask = (cell_timing_senses == "non_unate") & (cell_timing_types == "combinational")
                non_unate_indices = np.where(non_unate_mask)[0]
                
                if len(non_unate_indices) > 0:
                    # Change existing non_unate to positive_unate
                    cell_timing_senses[non_unate_indices] = "positive_unate"
                    
                    # Prepare negative_unate copies
                    neg_senses = ["negative_unate"] * len(non_unate_indices)
                    neg_src_names = [cell_src_names[i] for i in non_unate_indices]
                    neg_sink_names = [cell_sink_names[i] for i in non_unate_indices]
                    neg_timing_types = cell_timing_types[non_unate_indices]
                    neg_arc_delays = cell_arc_delays[non_unate_indices]
                    
                    # Concatenate all data at once
                    cell_timing_senses = np.concatenate([cell_timing_senses, neg_senses])
                    cell_src_names.extend(neg_src_names)
                    cell_sink_names.extend(neg_sink_names)
                    cell_timing_types = np.concatenate([cell_timing_types, neg_timing_types])
                    cell_arc_delays = np.vstack([cell_arc_delays, neg_arc_delays])
                
                # Update edge timing senses vectorized
                edge_mask = np.isin(cell_timing_types, ["rising_edge", "falling_edge"])
                cell_timing_senses[edge_mask] = cell_timing_types[edge_mask]
                
                # Vectorized delay extraction
                num_arcs = len(cell_timing_senses)
                cell_max_delay_rise = np.full(num_arcs, np.inf)
                cell_max_delay_fall = np.full(num_arcs, np.inf)
                
                # Check for late timing vectorized (first 4 values are NaN)
                is_late = np.isnan(cell_arc_delays[:, :4]).all(axis=1)
                
                # Process each timing sense type vectorized
                for sense, rise_early, fall_early, rise_late, fall_late in [
                    ("positive_unate", 0, 3, 4, 7),
                    ("negative_unate", 1, 2, 5, 6),
                    ("rising_edge", 0, 1, 4, 5),
                    ("falling_edge", 2, 3, 6, 7)
                ]:
                    sense_mask = cell_timing_senses == sense
                    if np.any(sense_mask):
                        sense_indices = np.where(sense_mask)[0]
                        
                        # Early timing
                        early_mask = sense_mask & ~is_late
                        if np.any(early_mask):
                            early_indices = np.where(early_mask)[0]
                            cell_max_delay_rise[early_indices] = cell_arc_delays[early_indices, rise_early]
                            cell_max_delay_fall[early_indices] = cell_arc_delays[early_indices, fall_early]
                        
                        # Late timing
                        late_mask = sense_mask & is_late
                        if np.any(late_mask):
                            late_indices = np.where(late_mask)[0]
                            cell_max_delay_rise[late_indices] = cell_arc_delays[late_indices, rise_late]
                            cell_max_delay_fall[late_indices] = cell_arc_delays[late_indices, fall_late]
                
                # Create cell arcs DataFrame
                cell_arcs_df = pl.DataFrame({
                    "from_pin.full_name": cell_src_names,
                    "to_pin.full_name": cell_sink_names,
                    "sense": cell_timing_senses.tolist(),
                    "delay_max_rise": cell_max_delay_rise.tolist(),
                    "delay_max_fall": cell_max_delay_fall.tolist()
                })
                
                # Filter out infinite delays
                cell_arcs_df = cell_arcs_df.filter(
                    (pl.col("delay_max_rise") != float('inf')) & 
                    (pl.col("delay_max_fall") != float('inf'))
                )
            else:
                # Empty DataFrame if no valid cell arcs
                cell_arcs_df = pl.DataFrame({
                    "from_pin.full_name": [],
                    "to_pin.full_name": [],
                    "sense": [],
                    "delay_max_rise": [],
                    "delay_max_fall": []
                })
        else:
            # Empty DataFrame if no cell arcs
            cell_arcs_df = pl.DataFrame({
                "from_pin.full_name": [],
                "to_pin.full_name": [],
                "sense": [],
                "delay_max_rise": [],
                "delay_max_fall": []
            })
        
        # === WIRE ARCS PROCESSING ===
        # Vectorized filtering for wire arcs
        wire_mask = arc_types_arr == "wire arc"
        wire_indices = np.where(wire_mask)[0]
        
        if len(wire_indices) > 0:
            # Extract wire arc data using vectorized operations
            wire_arc_delays = arc_delays_np[wire_indices]
            wire_src_names = [src_pin_names[i] for i in wire_indices]
            wire_sink_names = [sink_pin_names[i] for i in wire_indices]
            
            # Vectorized delay calculation
            # delay_max_rise = max(delay[3], delay[7])
            # delay_max_fall = max(delay[0], delay[4])
            wire_max_delay_rise = np.maximum(wire_arc_delays[:, 3], wire_arc_delays[:, 7])
            wire_max_delay_fall = np.maximum(wire_arc_delays[:, 0], wire_arc_delays[:, 4])
            
            # Create net arcs DataFrame
            net_arcs_df = pl.DataFrame({
                "from_pin.full_name": wire_src_names,
                "to_pin.full_name": wire_sink_names,
                "delay_max_rise": wire_max_delay_rise.tolist(),
                "delay_max_fall": wire_max_delay_fall.tolist()
            })
        else:
            # Empty DataFrame if no wire arcs
            net_arcs_df = pl.DataFrame({
                "from_pin.full_name": [],
                "to_pin.full_name": [],
                "delay_max_rise": [],
                "delay_max_fall": []
            })
        
        return cell_arcs_df, net_arcs_df
    
    def get_all_propagation_pin_names(seif):#
        return seif.timer.get_all_propagation_pin_names()
        
    def update_timing(self, node_pos, grad=False):
        node_lpos = (node_pos.detach() - self.node_size / 2).to(self.data.device)
        self.conn_node_lpos = torch.cat([
            node_lpos[self.mov_lhs:self.mov_rhs], self.fix_conn_node_lpos
        ], dim=0)
        
        self.timer.update_states()
        self.timer.update_rc(node_lpos, False, False, False)
        self.timer.update_timing(grad)
    
    def update_timing_eval(self, node_pos, grad=False):
        node_lpos = (node_pos.detach() - self.node_size / 2).to(self.data.device)
        self.conn_node_lpos = torch.cat([
            node_lpos[self.mov_lhs:self.mov_rhs], self.fix_conn_node_lpos
        ], dim=0)
        
        self.timer.update_states()
        self.timer.update_rc_flute(node_lpos, False)
        self.timer.update_timing(grad)
    
    def update_timing_calibrated(self, node_pos, record=False, grad=False):
        node_lpos = (node_pos.detach() - self.node_size / 2).to(self.data.device)
        self.conn_node_lpos = torch.cat([
            node_lpos[self.mov_lhs:self.mov_rhs], self.fix_conn_node_lpos
        ], dim=0)
        
        if record:
            self.timer.update_states()
            self.timer.update_rc_flute(node_lpos, True)
            self.timer.update_states()
            self.timer.update_rc(node_lpos, True, True, True)
        else:
            self.timer.update_states()
            self.timer.update_rc(node_lpos, False, True, True)
        self.timer.update_timing(grad)
        
    def update_timing_spef(self, grad=False):
        self.timer.update_states()
        self.timer.update_rc_spef()
        self.timer.update_timing(grad)
        
    def report_timing_slack(self):
        time_unit = self.timer.time_unit()
        self.timer.update_endpoints()
        wns_early, tns_early, wns_late, tns_late = self.timer.report_wns_and_tns()
        wns_early = (wns_early.item() * (time_unit * 1e9))
        wns_late = (wns_late.item() * (time_unit * 1e9))
        tns_early = (tns_early.item() * (time_unit * 1e9))
        tns_late = (tns_late.item() * (time_unit * 1e9))
        self.push_metric(-wns_late, -tns_late)
        return wns_early, tns_early, wns_late, tns_late

    def report_pin_slack(self):
        self.pin_slack = self.timer.report_pin_slack()
        return self.pin_slack
    
    def report_path(self, ep_name=None, el = -1, verbose=False):
        if ep_name is not None:
            ep_idx = self.pin_names.index(ep_name)
            path, at, delay = self.timer.report_path(ep_idx, el, verbose)
        else:
            path, at, delay = self.timer.report_path(-1, el, verbose)
        return path, at, delay
    
    def report_arrival(self, pin_name):
        pin_idx = self.pin_names.index(pin_name)
        return self.timer.report_pin_at()[pin_idx]
    
    def report_slew(self, pin_name):
        pin_idx = self.pin_names.index(pin_name)
        return self.timer.report_pin_slew()[pin_idx]
    
    def report_load(self, pin_name):
        pin_idx = self.pin_names.index(pin_name)
        return self.timer.report_pin_load()[pin_idx]

    def report_required(self, pin_name):
        pin_idx = self.pin_names.index(pin_name)
        return self.timer.report_pin_rat()[pin_idx]
    
    def report_slack(self, pin_name):
        pin_idx = self.pin_names.index(pin_name)
        return self.timer.report_pin_slack()[pin_idx]
    
    def commit_update_cell_timing_data(self):
        """
        Commit all pending cell timing updates to GPU.
        This method wraps the C++ gputimer commit_update_cell_timing_data functionality.
        """
        self.timer.commit_update_cell_timing_data()
    
    def update_timing_luts_for_cell_change(self, cell_name, old_cell_type, new_cell_type):
        """
        Update timing LUTs when a cell type changes.
        This method wraps the C++ gputimer update_timing_luts_for_cell_change functionality.
        
        Args:
            cell_name: Name of the cell that changed
            old_cell_type: Previous cell type name
            new_cell_type: New cell type name
        """
        self.timer.update_timing_luts_for_cell_change(cell_name, old_cell_type, new_cell_type)

    def get_node_critocality(self):
        pin_slacks, _ = torch.min((torch.nan_to_num(self.report_pin_slack()) * (1e-9 / self.timer.time_unit())).clamp(max=0), 1)
        endpoints_index = self.timer.endpoints_index().long()
        endpoints_index = torch.unique(endpoints_index)
        ep_id2node_id = self.data.pin_id2node_id[endpoints_index]
        ep_slacks = pin_slacks[endpoints_index]
        node_slacks = torch.zeros(self.node_weight.size(0), dtype=torch.float32, device=self.data.device)
        node_slacks.scatter_add_(0, ep_id2node_id, ep_slacks)
        node_critocality = torch.abs(node_slacks) / (torch.abs(node_slacks)).max()
        return node_critocality

    def step(self, ps, node_pos, data):
        slacks, _ = torch.min(torch.nan_to_num(self.report_pin_slack()).clamp(max=0), 1)
        delay_k, _ = self.timer.report_criticality_threshold(0.75, False, True)
        delay_1, pin_visited = self.timer.report_criticality_threshold(0.99, False, True)
        
        self.tns_record.append(self.recorder.tns[-1])
        self.wns_record.append(self.recorder.wns[-1])
        self.wns_max.append(slacks.min().item())
        self.delay_K_max.append(delay_k.max().item())
        self.delay_1_max.append(delay_1.max().item())
        
        window = min(10, len(self.wns_max))
        x_wns = torch.tensor(self.wns_max[-window:], dtype=torch.float32)
        x_delay_k = torch.tensor(self.delay_K_max[-window:], dtype=torch.float32)
        x_delay_1 = torch.tensor(self.delay_1_max[-window:], dtype=torch.float32)

        wns_mean = x_wns[-1]
        delay_k_mean = x_delay_k[-1]
        delay_1_mean = x_delay_1[-1]
        
        pin_weight = slacks.abs() / (np.abs(wns_mean)) * self.beta
        pin_weight += (delay_k / delay_k_mean.clamp(min=1)) * self.beta * 2
        pin_weight += torch.pow(2, (delay_1 / delay_1_mean.clamp(min=1))) * pin_visited.clamp(max=1)
        
        w_0 = pin_weight
        delta_w_0 = None
        delta_w_1 = None
        if self.w_1 is not None:
            delta_w_0 = w_0 - self.w_1
        if self.w_2 is not None:
            delta_w_1 = self.w_1 - self.w_2

        if delta_w_0 is not None and delta_w_1 is not None:
            decay = (self.decay * torch.pow(5, delta_w_0.clamp(min=0)) / self.decay_boost).clamp(max=0.5)
        else:
            decay = 1
            
        self.w_2 = self.w_1
        self.w_1 = pin_weight.clone()
        if self.history_x is None:
            self.history_x = self.timing_pin_weight.clone()
        self.timing_pin_weight = pin_weight.clamp(min=ps.timing_wl_weight)
        self.timing_pin_weight = (decay * self.timing_pin_weight + (1 - decay) * self.history_x) * self.global_weight
        self.timing_pin_weight = self.timing_pin_weight.contiguous().to(node_pos.device)
        self.history_x = self.timing_pin_weight.clone()
        
    def push_metric(self, wns, tns):
        metrics_dict = {
            "wns": wns,
            "tns": tns,
        }
        self.recorder.push(**metrics_dict)
         
    def visualize(self, args):
        file_prefix = "%s_" % args.design_name
        res_root = os.path.join(args.result_dir, args.exp_id)
        prefix = os.path.join(res_root, args.eval_dir, file_prefix)
        if not os.path.exists(os.path.dirname(prefix)):
            os.makedirs(os.path.dirname(prefix))
        self.recorder.visualize(prefix, True)

    # Gradient-related functions
    def report_pin_at_LSE(self):
        return self.timer.report_pin_at_LSE()
    
    def report_pin_slack_grad(self):
        return self.timer.report_pin_slack_grad()

def merged_wl_loss_grad_timing(
    node_pos,
    timing_pin_grads,
    pin_id2node_id,
    pin_rel_cpos,
    node2pin_list,
    node2pin_list_end,
    hyperedge_list,
    hyperedge_list_end,
    net_mask,
    net_weight,
    hpwl_scale,
    gamma,
    deterministic,
    cache_hpwl=True,
):
    (
        partial_wa_wl,
        node_grad,
        partial_hpwl,
    ) = wirelength_timing_cuda.merged_wl_loss_grad_timing(
        node_pos,
        timing_pin_grads,
        pin_id2node_id,
        pin_rel_cpos,
        node2pin_list,
        node2pin_list_end,
        hyperedge_list,
        hyperedge_list_end,
        net_mask,
        net_weight,
        hpwl_scale,
        gamma,
        deterministic,
    )
    return torch.sum(partial_wa_wl), node_grad
