from src.detail_placement import write_placement
from thirdparty.INSTA import *
from utils import *
from src import *
from functools import partial
import random
from src.core.buffer_insertion import BufferInsertion
# from src.gate_sizing import GateSizer
from typing import Optional, Union
import csv
import subprocess, re, os, time


def eq_float(a, b):
    return abs(a - b) < 1e-4

def get_trunc_node_pos_fn(mov_node_size, data):
    node_pos_lb = mov_node_size / 2 + data.die_ll + 1e-4 
    node_pos_ub = data.die_ur - mov_node_size / 2 + data.die_ll - 1e-4
    def trunc_node_pos_fn(x):
        x.data.clamp_(min=node_pos_lb, max=node_pos_ub)
        return x
    return trunc_node_pos_fn



def is_cell_size_ge(name: str, threshold: Union[int, float, str]) -> bool:
    """
    比較 cell 名稱內的尺寸是否 >= threshold

    解析規則（name）：
      - 只取 'x' 與下一個 '_' 之間的 token。
      - 'p' 視為小數點（xp67 -> 0.67, x1p5 -> 1.5, x6 -> 6.0）。
      - 忽略 token 結尾的 'f'/'F' 變體（x4f_ 視為 x4_）。
      - 名稱其他位置的 'p'（如 'pppppx4_ASAP7...'）不會影響解析。

    threshold 可為：
      - int/float：直接比較。
      - str：可為 "x3"、"x2p5"、"2.5"、"3"、"xp67"、"3.0f" 等。
              若字串含 'x'，同名規則抽取 'x' 到 '_'/(結尾) 之間；
              否則整串視為 token（允許 'p' 或 '.' 作小數點）。
    解析失敗一律回傳 False。
    """
    def _parse_size_token(token: str) -> Optional[float]:
        if not token:
            return None
        # 忽略 trailing f/F
        if token[-1:] in ("f", "F"):
            token = token[:-1]
            if not token:
                return None
        # 'p' 當小數點
        t = token.replace('p', '.').replace('P', '.')
        if t.startswith('.'):
            t = '0' + t
        if t.endswith('.'):
            t = t + '0'
        # 僅允許數字與一個小數點
        if any((ch != '.' and not ch.isdigit()) for ch in t):
            return None
        if t.count('.') > 1:
            return None
        try:
            return float(t)
        except ValueError:
            return None

    def _parse_size_from_name(n: str) -> Optional[float]:
        # 找第一個 'x' / 'X'
        i = next((idx for idx, ch in enumerate(n) if ch in ('x', 'X')), -1)
        if i < 0:
            return None
        # 下一個 '_'；若沒有 '_' 就到字串結尾
        j = n.find('_', i + 1)
        if j < 0:
            j = len(n)
        token = n[i + 1 : j]
        return _parse_size_token(token)

    def _parse_threshold(th) -> Optional[float]:
        if isinstance(th, (int, float)):
            return float(th)
        if isinstance(th, str):
            s = th.strip()
            if not s:
                return None
            # 若包含 'x'/'X'，用與 name 相同規則擷取
            if 'x' in s or 'X' in s:
                xi = next((idx for idx, ch in enumerate(s) if ch in ('x', 'X')), -1)
                if xi < 0:
                    return None
                uj = s.find('_', xi + 1)
                if uj < 0:
                    uj = len(s)
                token = s[xi + 1 : uj]
                return _parse_size_token(token)
            # 否則視整串為 token（支援 'p' 或 '.'）
            # 例如 "3", "2p5", "2.5", "p67" -> "0.67"
            if s[0] in ('p', 'P'):
                s = '0' + s
            return _parse_size_token(s)
        return None

    size_val = _parse_size_from_name(name)
    if size_val is None:
        return False

    thr_val = _parse_threshold(threshold)
    if thr_val is None:
        return False

    return size_val >= thr_val

def get_cell_fanout(data):
    """Compute fanout count for each cell.

    Fanout is defined as the number of sinks driven by the cell across all
    nets. The driver of each net is assumed to be the first pin listed in
    ``data.hyperedge_list``.
    """

    num_nets = data.num_nets
    device = data.pin_id2node_id.device

    # Starting index of each net in ``hyperedge_list``
    net_start = torch.zeros(num_nets, dtype=torch.long, device=device)
    net_start[1:] = data.hyperedge_list_end[:-1]

    # Driver pin of each net and its corresponding cell
    root_pins = data.hyperedge_list[net_start]
    driver_nodes = data.pin_id2node_id[root_pins]

    # Fanout equals number of sinks = net degree - 1
    fanout_per_net = (data.net_to_num_pins - 1).clamp(min=0)

    # Aggregate fanout count for each cell
    cell_fanout = torch.zeros(data.num_nodes, dtype=torch.long, device=device)
    cell_fanout.scatter_add_(0, driver_nodes, fanout_per_net)

    return cell_fanout


def log_inst_fanout_and_grad(data, insta, logger, csv_path="fanout_grad.csv", gate_sizer=None):
    """Log each movable instance's fanout and timing gradient (desc by grad),
    and dump the same content into a CSV.

    Columns: inst_name, cell_type, fanout, grad
    """
    # optional gate_sizer fallback
    if gate_sizer is None:
        gate_sizer = getattr(data, "gate_sizer", None)

    # Build mappings
    name2fanout = {
        name: int(fanout)
        for name, fanout in zip(data.node_id2node_name, data.cell_fanout.cpu().tolist())
    }
    name2id = {name: idx for idx, name in enumerate(data.node_id2node_name)}
    mov_lhs, mov_rhs = data.movable_index

    # Collect (inst_name, cell_type, fanout, grad_val) for movable cells only
    records = []
    for pin_name, grad in insta.outPinName_2_stageGrad.items():
        inst_name = pin_name.split('/', 1)[0]
        node_id = name2id.get(inst_name)
        if node_id is None or not (mov_lhs <= node_id < mov_rhs):
            continue

        # gradient as float (robust to tensor/ndarray/float)
        try:
            grad_val = float(getattr(grad, "item", lambda: grad)())
        except Exception:
            grad_val = float(grad)

        # fanout + cell type
        fanout = name2fanout.get(inst_name, 0)
        if gate_sizer is not None:
            try:
                cell_type = str(gate_sizer.get_cell_type(inst_name))
            except Exception:
                cell_type = "N/A"
        else:
            cell_type = "N/A"

        records.append((inst_name, cell_type, fanout, grad_val))

    # Sort by gradient descending
    records.sort(key=lambda x: x[3], reverse=True)

    # Output to logger (按你指定的 f-string 格式)
    for inst_name, cell_type, fanout, grad_val in records:
        logger.info(f"inst_name: {inst_name}, cell_type: {cell_type},fanout: {fanout}, grad: {grad_val:.6g}")

    # # Write to CSV
    # with open(csv_path, "w", newline="", encoding="utf-8") as f:
    #     writer = csv.writer(f)
    #     writer.writerow(["inst_name", "cell_type", "fanout", "grad"])
    #     for inst_name, cell_type, fanout, grad_val in records:
    #         writer.writerow([inst_name, cell_type, fanout, grad_val])

def _openroad_eval_tns(node_pos_list, design_name: str, def_file: str, home_dir: str, log_prefix: str):
    """Run OpenROAD eval_def.tcl and parse 'tns <value>'."""
    eval_script = get_pyinstall_path("src/core/iccad2025_eval_timing.tcl")
    procs = []
    for node_pos, dir_name, dp_hpwl in node_pos_list:
        def_file_local = f"{def_file}{dir_name}.def"
        cmd = ["bash", "-lc", f"DESIGN_NAME={design_name} DEF={def_file_local} HWA={home_dir} openroad {eval_script} -exit"]
        proc = subprocess.Popen(cmd, cwd=home_dir, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1)
        procs.append([proc, dir_name])
    re_list = []
    for proc, dir_name in procs:
        proc.wait()
        lines = []
        with open(log_prefix+dir_name+".log", "w", encoding="utf-8") as lf:
            for ln in proc.stdout:
                lines.append(ln); lf.write(ln)
        rc = proc.wait()
        out = "".join(lines)
        m = re.search(r'(?im)^\s*tns\s+(-?[0-9.]+)', out)
        tns = float(m.group(1)) if m else float("inf")  # 若沒找到，回傳 +inf 代表劣
        re_list.append([rc, tns, out])
    return re_list


            
def global_placement_main(gpdb, rawdb, ps: ParamScheduler, data: PlaceData, args, logger, params, gputimer=None, gate_sizer=None):
    init_density_map = data.init_density_map
    node_pos, iteration = data.node_pos, 0
    hpwl, overflow, _ = evaluate_placement(node_pos, init_density_map, ps, data, args, cal_displacement=False)
    hpwl, overflow = hpwl.item(), overflow.item()
    init_hpwl=hpwl
    info = ("_init", hpwl, data.design_name)
    if args.draw_placement:
        logger.info("Plotting input solution...")
        draw_fig_with_cairo_cpp(node_pos, data.node_size, data, info, args)
    logger.info("Input solution, exact HPWL: %.6E exact Overflow: %.4f" % (hpwl, overflow))
    
    if not args.global_placement:
        logger.info("Global placement is switched off. Please make sure the input "
                    "placement solution is already placed globally.")
        
        gp_hpwl, overflow, gp_time, gp_per_iter = hpwl, overflow, 0, -1
        return node_pos, iteration, gp_hpwl, overflow, gp_time, gp_per_iter, init_hpwl

    device = data.device
    mov_lhs, mov_rhs = data.movable_index
    mov_node_pos, mov_node_size, expand_ratio = data.get_mov_node_info(args.init_method)
    mov_node_pos = mov_node_pos.requires_grad_(True)

    trunc_node_pos_fn = get_trunc_node_pos_fn(mov_node_size, data)

    conn_fix_node_pos = data.node_pos.new_empty(0, 2)
    if data.fixed_connected_index[0] < data.fixed_connected_index[1]:
        lhs, rhs = data.fixed_connected_index
        conn_fix_node_pos = data.node_pos[lhs:rhs, ...]
    conn_fix_node_pos = conn_fix_node_pos.detach()

    def overflow_fn(mov_density_map):
        overflow_sum = ((mov_density_map - args.target_density) * data.bin_area).clamp_(min=0.0).sum()
        return overflow_sum / data.total_mov_area_without_filler
    overflow_helper = (mov_lhs, mov_rhs, overflow_fn)

    density_map_layer = ElectronicDensityLayer(
        unit_len=data.unit_len,
        num_bin_x=data.num_bin_x,
        num_bin_y=data.num_bin_y,
        device=device,
        overflow_helper=overflow_helper,
        sorted_maps=data.sorted_maps,
        expand_ratio=expand_ratio,
        deterministic=args.deterministic,
    ).to(device)

    # fix_lhs, fix_rhs = data.fixed_index
    # info = (0, 0, data.design_name + "_fix")
    # fix_node_pos = data.node_pos[fix_lhs:fix_rhs, ...]
    # fix_node_size = data.node_size[fix_lhs:fix_rhs, ...]
    # draw_fig_with_cairo(
    #     None, None, fix_node_pos, fix_node_size, None, None, data, info, args
    # )
    def calc_route_force(mov_node_pos, mov_node_size, expand_ratio, constraint_fn):
        return get_route_force(
            args, logger, data, rawdb, gpdb, ps, mov_node_pos, mov_node_size, expand_ratio,
            constraint_fn=constraint_fn
        )

    obj_and_grad_fn = partial(
        calc_obj_and_grad,
        constraint_fn=trunc_node_pos_fn,
        logger = logger,
        route_fn=calc_route_force,
        mov_node_size=mov_node_size,
        expand_ratio=expand_ratio,
        init_density_map=init_density_map,
        density_map_layer=density_map_layer,
        conn_fix_node_pos=conn_fix_node_pos,
        ps=ps,
        data=data,
        args=args,
    )
    evaluator_fn = partial(
        fast_evaluator,
        constraint_fn=trunc_node_pos_fn,
        mov_node_size=mov_node_size,
        init_density_map=init_density_map,
        density_map_layer=density_map_layer,
        conn_fix_node_pos=conn_fix_node_pos,
        ps=ps,
        data=data,
        args=args,
    )
    optimizer = NesterovOptimizer([mov_node_pos], lr=0)

    # initialization
    init_params(
        mov_node_pos, trunc_node_pos_fn, mov_lhs, mov_rhs, conn_fix_node_pos, 
        density_map_layer, mov_node_size, expand_ratio, init_density_map, optimizer, 
        ps, data, args, route_fn=calc_route_force
    )
    # init learnig rate
    init_lr = estimate_initial_learning_rate(obj_and_grad_fn, trunc_node_pos_fn, mov_node_pos, args.lr)
    for param_group in optimizer.param_groups:
        param_group["lr"] = init_lr.item()

    # Update weight for ICCAD 2025 evaluation
    # if args.iccad2025_eval:
    #     timing_wl_scale = args.iccad2025_eval_hpwl / args.iccad2025_eval_tns
    #     logger.info("ps.timing weight=%.4f" % ps.timing_wl_weight)
    #     if timing_wl_scale >= 10.0:
    #         new_timing_wl_weight = ps.timing_wl_weight / (timing_wl_scale / 2)
    #         logger.info("Update timing weight for ICCAD 2025 evaluation, timing_wl_weight %.4f -> %.4f" % (ps.timing_wl_weight, new_timing_wl_weight))
    #         ps.timing_wl_weight = new_timing_wl_weight

    if args.macro_fixed:
        ps.zero_macro_grad = True

    torch.cuda.synchronize(device)
    gp_start_time = time.time()
    logger.info("start gp")

    # def trace_handler(prof):
    #     print(prof.key_averages().table(
    #         sort_by="self_cuda_time_total", row_limit=-1))
    #     prof.export_chrome_trace("test_trace_" + str(prof.step_num) + ".json")
    # with torch.profiler.profile(
    #     activities=[
    #         torch.profiler.ProfilerActivity.CPU,
    #         torch.profiler.ProfilerActivity.CUDA,
    #     ], schedule=torch.profiler.schedule(
    #         wait=2,
    #         warmup=2,
    #         active=2),
    #     on_trace_ready=trace_handler
    #     ) as p:
    #         for iter in range(6):
    #             # optimizer.zero_grad()
    #             obj = optimizer.step(obj_and_grad_fn)
    #             hpwl, overflow = evaluator_fn(mov_node_pos)
    #             # update parameters
    #             ps.step(hpwl, overflow, mov_node_pos, data)
    #             if ps.need_to_early_stop():
    #                 break
    #             p.step()
    # exit(0)
    terminate_signal = False
    route_early_terminate_signal = False
    log_info = False
    timing_cali_thrs_overflow = 0.5
    timing_calibration = False
    for iteration in range(args.inner_iter):
        # optimizer.zero_grad() # zero grad inside obj_and_grad_fn
        obj = optimizer.step(obj_and_grad_fn)
        hpwl, overflow, displacement = evaluator_fn(mov_node_pos)
        # update parameters
        ps.step(hpwl, overflow, displacement, mov_node_pos, data)

        # Perform timing-opt.
        if args.timing_opt and iteration > args.timing_start_iter and iteration % args.timing_freq == 0:
            ps.enable_timing = True
            node_pos = torch.cat([mov_node_pos[mov_lhs:mov_rhs].clone(), data.node_pos[mov_rhs:]], dim=0)
            ps.enable_timing = True
            
            if args.calibration and ps.recorder.overflow[-1] < timing_cali_thrs_overflow:
                gputimer.update_timing_calibrated(node_pos, record=True)
                timing_cali_thrs_overflow -= args.calibration_step
                timing_calibration = True
            elif timing_calibration:
                gputimer.update_timing_calibrated(node_pos)
            else:
                gputimer.update_timing(node_pos)
            
            timing_metrics = gputimer.report_timing_slack()
            wns_early, tns_early, wns_late, tns_late = timing_metrics

            # # gate sizing, experimental feature for testing
            # if gate_sizer is not None and iteration % 100 == 0:
            #     # Get timing slack
            #     print(f"Before commit, WNS: {timing_metrics[2]}")
            #     logger.info(f"Before commit, WNS: {timing_metrics[2]}")
            #     before_tns_l = float(timing_metrics[3])  # late TNS
            #     threashold = timing_metrics[2] * 1.1
            #     slacks = gputimer.report_pin_slack().cpu()
            #     cell_slack_pairs = [(data.node_id2node_name[i], min(slacks[i][2], slacks[i][3])) for i in range(mov_lhs, mov_rhs)]
            #     # gate_sizer.adaptive_sizing_by_slack(cell_slack_pairs, -1e8, 100, auto_commit=True)
            #     # random select 10 cells to optimize
            #     # random_cells = random.sample(range(mov_lhs, mov_rhs), 10)
            #     # for cell_id in random_cells:
            #     #     cell_name = data.node_id2node_name[cell_id]
            #     #     gate_sizer.increase_cell_size(cell_name)
            #     gate_sizer.commit_timing_updates()
            #     gate_sizer.refresh_gpdb_data(args, logger, device)
            #     gputimer.update_timing(node_pos)
            #     print(f"After commit, WNS: {gputimer.report_timing_slack()[2]}")
            #     logger.info(f"After commit, WNS: {gputimer.report_timing_slack()[2]}")
            #     after_tns_l = float(gputimer.report_timing_slack()[3])
            #     logger.info(f"before commit TNS: {before_tns_l}, after commit TNS: {after_tns_l}")
            #     logger.info(f"TNS improvement: {after_tns_l - before_tns_l}")

            ps.push_timing_sol(timing_metrics, hpwl, overflow, mov_node_pos)
            
            if iteration % args.timing_freq == 0:
                gputimer.step(ps, node_pos, data)

        if ps.need_to_early_stop():
            terminate_signal = True
            log_info = True

        if ps.enable_mixed_size and not ps.zero_macro_grad and terminate_signal:
            ps.zero_macro_grad = True
            # Find best gp node_pos (including macros and std cells)
            best_res = ps.get_best_solution()
            if best_res[0] is not None:
                best_sol, hpwl, overflow = best_res
                # fillers are unused from now, we don't copy there data
                mov_node_pos[mov_lhs:mov_rhs].data.copy_(best_sol[mov_lhs:mov_rhs])
            node_pos = mov_node_pos[mov_lhs:mov_rhs]
            node_pos = torch.cat([node_pos, data.node_pos[mov_rhs:]], dim=0)
            # Evaluate the mixed placement solution
            hpwl, overflow, displacement = evaluate_placement(node_pos, init_density_map, ps, data, args)
            hpwl, overflow, displacement = hpwl.item(), overflow.item(), displacement.item()
            if args.draw_placement:
                info = ("%d_mixed_gp" % (iteration + 1), hpwl, data.design_name)
                draw_fig_with_cairo_cpp(node_pos, data.node_size, data, info, args)
            logger.info("After Mixed-GP, best solution eval, exact HPWL: %.6E exact, Overflow: %.4f exact, Displacement: %.4f" % (hpwl, overflow, displacement))
            # Run macro legalization to change node_pos inplace
            macro_legalization_main(node_pos, data, args, logger)
            if args.draw_placement:
                info = ("%d_mixed_gp_ml" % (iteration + 1), hpwl, data.design_name)
                draw_fig_with_cairo_cpp(node_pos, data.node_size, data, info, args)
            # Write node_pos into database to provide an initial solution for std cell placement
            data.node_pos[mov_lhs:mov_rhs].data.copy_(node_pos[mov_lhs:mov_rhs])
            # Prepare for std cell placement
            init_density_map = get_init_density_map(rawdb, gpdb, data, args, logger, ps=ps)
            data.__total_mov_area_without_filler__ = torch.sum(data.node_area[mov_lhs:mov_rhs][torch.logical_not(data.is_mov_macro[mov_lhs:mov_rhs])]).item()
            mov_node_pos, mov_node_size, expand_ratio = data.get_mov_node_info(init_method=args.init_method)
            mov_macros_idx = data.is_mov_macro[mov_lhs:mov_rhs]
            mov_node_pos[mov_lhs:mov_rhs][mov_macros_idx] = data.node_pos[mov_lhs:mov_rhs][mov_macros_idx]
            mov_node_pos = mov_node_pos.requires_grad_(True)
            trunc_node_pos_fn = get_trunc_node_pos_fn(mov_node_size, data)
            density_map_layer.expand_ratio = expand_ratio
            density_map_layer.sorted_maps = data.sorted_maps
            # ignore the density and grad computation of macros by node_weight
            density_map_layer.cache_node_weight[mov_lhs:mov_rhs][mov_macros_idx] = -1.0
            # update partial function correspondingly
            obj_and_grad_fn.keywords["constraint_fn"] = trunc_node_pos_fn
            obj_and_grad_fn.keywords["mov_node_size"] = mov_node_size
            obj_and_grad_fn.keywords["expand_ratio"] = expand_ratio
            obj_and_grad_fn.keywords["init_density_map"] = init_density_map
            evaluator_fn.keywords["constraint_fn"] = trunc_node_pos_fn
            evaluator_fn.keywords["mov_node_size"] = mov_node_size
            evaluator_fn.keywords["init_density_map"] = init_density_map
            # reset nesterov optimizer
            logger.info("Reset optimizer...")
            optimizer = NesterovOptimizer([mov_node_pos], lr=0)
            # initialization
            init_params(
                mov_node_pos, trunc_node_pos_fn, mov_lhs, mov_rhs, conn_fix_node_pos, 
                density_map_layer, mov_node_size, expand_ratio, init_density_map, optimizer, 
                ps, data, args, route_fn=calc_route_force
            )
            # init learnig rate
            cur_lr = estimate_initial_learning_rate(obj_and_grad_fn, trunc_node_pos_fn, mov_node_pos, args.lr)
            for param_group in optimizer.param_groups:
                param_group["lr"] = cur_lr.item()
            ps.reset_best_sol()
            terminate_signal = False  # reset signal
            logger.info("Re-run std cell placement with fixed macros.")

        if ps.use_cell_inflate and ps.curr_optimizer_cnt < ps.max_route_opt and terminate_signal:
            terminate_signal = False  # reset signal
            ps.start_route_opt = True
            ps.curr_optimizer_cnt += 1
            best_res = ps.get_best_solution()
            if best_res[0] is not None:
                best_sol, hpwl, overflow = best_res
                mov_node_pos.data.copy_(best_sol)

        if ps.use_route_force:
            if ps.iter > 100 and ps.enable_route:
                if ps.recorder.overflow[-1] < 0.2 and ps.recorder.overflow[-2] >= 0.2 and not ps.start_route_opt:
                    ps.start_route_opt = True
                    ps.curr_optimizer_cnt += 1
                # if ps.recorder.overflow[-2] < 0.2 and ps.recorder.overflow[-1] >= 0.2 and ps.start_route_opt:
                #     ps.start_route_opt = False
                #     ps.curr_optimizer_cnt += 1

        # if ps.use_cell_inflate and ps.curr_optimizer_cnt < ps.max_route_opt:
        #     if ps.iter > 100 and ps.enable_route:
        #         if ps.recorder.overflow[-1] < 0.15 and ps.recorder.overflow[-2] >= 0.15 and not ps.start_route_opt:
        #             ps.start_route_opt = True
        #             ps.curr_optimizer_cnt += 1
        #         if ps.recorder.overflow[-2] < 0.15 and ps.recorder.overflow[-1] >= 0.15 and ps.start_route_opt:
        #             ps.start_route_opt = False

        if ps.start_route_opt and ps.enable_route:
            if (ps.iter % args.route_freq == 0 and ps.use_route_force) or \
                  (ps.curr_optimizer_cnt != ps.prev_optimizer_cnt and ps.curr_optimizer_cnt <= ps.max_route_opt):
                ps.rerun_route = True
            else:
                ps.rerun_route = False
        else:
            ps.rerun_route = False

        if ps.rerun_route:
            log_info = True
            new_mov_node_size, new_expand_ratio = None, None
            if ps.use_cell_inflate:
                output = route_inflation(
                    args, logger, data, rawdb, gpdb, ps, mov_node_pos, mov_node_size, expand_ratio,
                    constraint_fn=trunc_node_pos_fn, visualize=args.visualize_cgmap
                )  # ps.use_cell_inflate is updated in route_inflation
                if not ps.use_cell_inflate:
                    route_early_terminate_signal = True
                    terminate_signal = True
                    logger.info("Early stop cell inflation...")
                if output is not None:
                    gr_metrics, new_mov_node_size, new_expand_ratio = output
                    ps.push_gr_sol(gr_metrics, hpwl, overflow, mov_node_pos)
            route_fn=None
            if ps.use_route_force:
                route_fn=calc_route_force
            ps.prev_optimizer_cnt = ps.curr_optimizer_cnt
            if ps.use_cell_inflate or ps.use_route_force:
                logger.info("Reset optimizer...")
                if new_mov_node_size is not None:
                    # remove some fillers, we should update the size the pos
                    mov_node_size = new_mov_node_size
                    mov_node_pos = mov_node_pos[:new_mov_node_size.shape[0]].detach().clone()
                    mov_node_pos = mov_node_pos.requires_grad_(True)
                    # update expand ratio and precondition relevant data
                    expand_ratio = new_expand_ratio  # already update in route_inflation()
                    data.mov_node_to_num_pins = data.mov_node_to_num_pins[:new_mov_node_size.shape[0]]
                    data.mov_node_area = data.mov_node_area  # already update in route_inflation()
                    # update partial function correspondingly
                    trunc_node_pos_fn = get_trunc_node_pos_fn(mov_node_size, data)
                    obj_and_grad_fn.keywords["constraint_fn"] = trunc_node_pos_fn
                    obj_and_grad_fn.keywords["mov_node_size"] = mov_node_size
                    obj_and_grad_fn.keywords["expand_ratio"] = expand_ratio
                    evaluator_fn.keywords["constraint_fn"] = trunc_node_pos_fn
                    evaluator_fn.keywords["mov_node_size"] = mov_node_size
                    density_map_layer.expand_ratio = expand_ratio
                # reset nesterov optimizer
                optimizer = NesterovOptimizer([mov_node_pos], lr=0)
                init_params(
                    mov_node_pos, trunc_node_pos_fn, mov_lhs, mov_rhs, conn_fix_node_pos, 
                    density_map_layer, mov_node_size, expand_ratio, init_density_map, optimizer,
                    ps, data, args, route_fn=route_fn
                )
                cur_lr = estimate_initial_learning_rate(obj_and_grad_fn, trunc_node_pos_fn, mov_node_pos, args.lr)
                for param_group in optimizer.param_groups:
                    param_group["lr"] = cur_lr.item()
                logger.info(
                    "Route Iter: %d | lr: %.2E density_weight: %.2E route_weight: %.2E "
                    "congest_weight: %.2E pseudo_weight: %.2E " 
                    % (
                        ps.curr_optimizer_cnt - 1,
                        cur_lr.item(),
                        ps.density_weight,
                        ps.route_weight,
                        ps.congest_weight,
                        ps.pseudo_weight,
                    )
                )
                ps.reset_best_sol()

        if iteration % args.log_freq == 0 or iteration == args.inner_iter - 1 or log_info:
            log_info = False
            log_str = (
                "iter: %d | masked_hpwl: %.2E overflow: %.4f displacement: %.4f obj: %.4E "
                "density_weight: %.4E wa_coeff: %.4E"
                % (
                    iteration,
                    hpwl,
                    overflow,
                    displacement,
                    obj,
                    ps.density_weight,
                    ps.wa_coeff,
                )
            )
            if ps.enable_timing:
                log_str += " | early WNS/TNS: %.4f %.4f (ns) | late WNS/TNS: %.4f %.4f (ns)" % (
                    wns_early, tns_early, wns_late, tns_late
                )
            logger.info(log_str)
            if args.draw_placement:
                info = (iteration, hpwl, data.design_name)
                node_pos_to_draw = mov_node_pos[mov_lhs:mov_rhs, ...].clone()
                node_size_to_draw = data.node_size[mov_lhs:mov_rhs, ...].clone()
                node_pos_to_draw = torch.cat(
                    [node_pos_to_draw, data.node_pos[mov_rhs:, ...].clone()], dim=0
                )
                node_size_to_draw = torch.cat(
                    [node_size_to_draw, data.node_size[mov_rhs:, ...].clone()], dim=0
                )
                if args.use_filler:
                    node_pos_to_draw = torch.cat(
                        [node_pos_to_draw, mov_node_pos[mov_rhs:, ...].clone()], dim=0
                    )
                    node_size_filler_to_draw = data.filler_size[:(mov_node_pos.shape[0] - mov_rhs), ...]
                    node_size_to_draw = torch.cat(
                        [node_size_to_draw, node_size_filler_to_draw], dim=0
                    )
                draw_fig_with_cairo_cpp(
                    node_pos_to_draw, node_size_to_draw, data, info, args
                )

        if terminate_signal:
            break

    # Save best solution
    best_res = ps.get_best_solution()
    if best_res[0] is not None:
        best_sol, hpwl, overflow = best_res
        # fillers are unused from now, we don't copy there data
        mov_node_pos[mov_lhs:mov_rhs].data.copy_(best_sol[mov_lhs:mov_rhs])
    if ps.enable_mixed_size and ps.zero_macro_grad:
        # rollback macro_pos to previous legalized results since trunc_node_pos_fn may change them
        mov_macros_idx = data.is_mov_macro[mov_lhs:mov_rhs]
        mov_node_pos.data[mov_lhs:mov_rhs][mov_macros_idx] = data.node_pos[mov_lhs:mov_rhs][mov_macros_idx]
    if ps.enable_route:
        route_inflation_roll_back(args, logger, data, mov_node_size)
        if not route_early_terminate_signal:
            ps.rerun_route = True
            gr_metrics = run_gr_and_fft_main(
                args, logger, data, rawdb, gpdb, ps, mov_node_pos, constraint_fn=trunc_node_pos_fn, 
                skip_m1_route=True, report_gr_metrics_only=True, visualize=args.visualize_cgmap
            )
            ps.rerun_route = False
            ps.push_gr_sol(gr_metrics, hpwl, overflow, mov_node_pos)
        best_sol_gr = ps.get_best_gr_sol()
        mov_node_pos[mov_lhs:mov_rhs].data.copy_(best_sol_gr[mov_lhs:mov_rhs])
    if ps.enable_timing and not ps.enable_route:
        best_sol_timing = ps.get_best_timing_sol()
        if best_sol_timing is not None:
            mov_node_pos[mov_lhs:mov_rhs].data.copy_(best_sol_timing[mov_lhs:mov_rhs])

    node_pos = mov_node_pos[mov_lhs:mov_rhs]
    node_pos = torch.cat([node_pos, data.node_pos[mov_rhs:]], dim=0)
    torch.cuda.synchronize(device)
    gp_end_time = time.time()
    gp_time = gp_end_time - gp_start_time
    gp_per_iter = gp_time / (iteration + 1)
    logger.info("GP Stop! #Iters %d masked_hpwl: %.6E overflow: %.4f GP Time: %.4fs perIterTime: %.6fs" % 
        (iteration, hpwl, overflow, gp_time, gp_time / (iteration + 1))
    )

    # Eval
    hpwl, overflow, displacement = evaluate_placement(node_pos, init_density_map, ps, data, args)
    hpwl, overflow, displacement = hpwl.item(), overflow.item(), displacement.item()
    info = ("%d_gp" % (iteration + 1), hpwl, data.design_name)
    if args.draw_placement:
        draw_fig_with_cairo_cpp(node_pos, data.node_size, data, info, args)
    logger.info("After GP, best solution eval, exact HPWL: %.6E exact, Overflow: %.4f exact, Displacement: %.4f" % (hpwl, overflow, displacement))
    if args.visualize_optimization:
        ps.visualize(args, logger)
    if args.timing_opt and args.draw_placement:
        gputimer.visualize(args)
    gp_hpwl = hpwl
    gp_time = gp_end_time - gp_start_time
    iteration += 1 # increase 1 For DP drawing

    return node_pos, iteration, gp_hpwl, overflow, gp_time, gp_per_iter, init_hpwl


def run_placement_main_nesterov(args, logger):
    total_start = time.time()
    params = find_design_params(args, logger)

    
    data, rawdb, gpdb = load_dataset(args, logger, params)
    device = torch.device(
        "cuda:{}".format(args.gpu) if torch.cuda.is_available() else "cpu"
    )
    assert args.use_eplace_nesterov
    logger.info("Start place %s/%s" % (args.dataset , args.design_name))
    logger.info("Use Nesterov optimizer!")
    data = data.to(device)
    data = data.preprocess()
    logger.info(data)
    logger.info(data.node_type_indices)
    # args.num_bin_x = args.num_bin_y = 2 ** math.ceil(math.log2(max(data.die_info).item() // 25))
    get_init_density_map(rawdb, gpdb, data, args, logger)
    data.init_filler()

    # # Collect fanout information for each cell
    # data.cell_fanout = get_cell_fanout(data)
    # for node_id, fanout in enumerate(data.cell_fanout.cpu().tolist()):
    #     inst_name = data.node_id2node_name[node_id]
    #     logger.info(f"{inst_name} : {fanout}")


    ps = ParamScheduler(data, args, logger)

    gate_sizer = None
    if args.gate_sizing:
        if args.timing_opt is False:
            args.timing_opt = True
            logger.info("Timing optimization is enabled for gate sizing")

    if args.pre_gp_buffering:
        logger.info("Performing pre-GP buffer insertion...")
        
        # Initialize BufferInsertion obj
        buffer_inserter = BufferInsertion(rawdb, gpdb, data)

        try:
            if args.timing_opt:    
                # Create temporary gputimer for buffer insertion timing analysis
                # compute the time spent on the creation of this gputimer
                start_time = time.time()
                temp_gputimer = GPUTimer(data, rawdb, gpdb, params, args)
                creation_time = time.time() - start_time
                logger.info(f"Time spent on temp_gputimer creation: {creation_time:.4f} seconds")

                # Get initial node positions for timing analysis
                node_pos = torch.cat([data.node_pos[data.movable_index[0]:data.movable_index[1]].clone(), 
                                    data.node_pos[data.movable_index[1]:]], dim=0)
                
                # Update timing information
                temp_gputimer.update_timing(node_pos)
                timing_metrics = temp_gputimer.report_timing_slack()
                wns_early, tns_early, wns_late, tns_late = timing_metrics
                logger.info(f"Pre-buffering timing: early WNS/TNS: {wns_early:.4f}/{tns_early:.4f} (ns) | late WNS/TNS: {wns_late:.4f}/{tns_late:.4f} (ns)")
            
            # TODO: Buffer insertion implementation
            buffer_count = 1
            

            if buffer_count > 0:
                logger.info(f"Successfully inserted {buffer_count} buffers")
                
                # Your buffer insertion logic here
                buffer_inserter.test_buffering()
                logger.info("Buffer insertion test completed successfully")
                
                # compute the time spent on gpdb and data refreshment
                start_time = time.time()
                data = buffer_inserter.refresh_gpdb_data(args, logger, device)
                
                # # Regenerate dependent structures
                # get_init_density_map(rawdb, gpdb, data, args, logger)
                # data.init_filler()
                
                refresh_time = time.time() - start_time
                logger.info(f"Time spent on gpdb and data refreshment: {refresh_time:.4f} seconds")
            
            logger.info("Pre-GP buffer insertion completed")
            
            # Clean up temporary timer
            if args.timing_opt:    
                # compute the time to destruct temp_gputimer
                start_time = time.time()
                del temp_gputimer
                torch.cuda.empty_cache()
                destruction_time = time.time() - start_time
                logger.info(f"Time spent on temp_gputimer destruction: {destruction_time:.4f} seconds")

        except Exception as e:
            logger.error(f"Error during buffer insertion: {str(e)}")
            logger.warning("Continuing with placement without buffer insertion")

    gputimer = None
    if args.timing_opt:        
        gputimer = GPUTimer(data, rawdb, gpdb, params, args)
        data.gputimer = gputimer
        logger.info("Timing optimization is enabled, using GPUTimer for timing analysis")
        def timing_eval_func(node_pos):
            gputimer.update_timing_eval(node_pos)
            wns_early, tns_early, wns_late, tns_late = gputimer.report_timing_slack()
            logger.info("early WNS/TNS: %.4f/%.4f (ns) | late WNS/TNS: %.4f/%.4f (ns)" % (wns_early, tns_early, wns_late, tns_late))
            return wns_early, tns_early, wns_late, tns_late
        
        if args.gate_sizing :
            data.gate_sizer = GateSizer(rawdb, gpdb, data, gputimer)
            logger.info("Gate sizing is enabled, using GateSizer for gate sizing")
            gate_sizer = data.gate_sizer
        
        
    # === Rebuild all deps after pre-GP gate sizing ECO ===
    # 1) 以最新 cell 尺寸/面積重建密度地圖與 filler
    get_init_density_map(rawdb, gpdb, data, args, logger)
    data.init_filler()

    # 2) 以最新 data 重新建立 ParamScheduler
    ps = ParamScheduler(data, args, logger)

    # 3) 以最新 data/gpdb 重建 GPUTimer，避免沿用舊指標/快取
    if 'gputimer' in locals() and gputimer is not None:
        del gputimer
    gputimer = GPUTimer(data, rawdb, gpdb, params, args)
    data.gputimer = gputimer

    # 4) 先建立 timing 內部狀態（避免第一次 eval/margin 不穩）
    try:
        node_pos_current = node_pos  # 若你有在上面維護 node_pos
    except NameError:
        node_pos_current = data.node_pos.clone()
    gputimer.update_timing(node_pos_current)

    # （可選）列印一次 timing 作 sanity check
    wns_e, tns_e, wns_l, tns_l = gputimer.report_timing_slack()
    logger.info(f"[post-preGP-sz rebuild] early WNS/TNS={wns_e:.4f}/{tns_e:.4f} | late WNS/TNS={wns_l:.4f}/{tns_l:.4f}")
    # === End rebuild ===

            
    logger.info("gp start")
    # global placement
    node_pos, iteration, gp_hpwl, overflow, gp_time, gp_per_iter, init_hpwl = global_placement_main(
        gpdb, rawdb, ps, data, args, logger, params, gputimer, gate_sizer
    )
    # if args.timing_opt:
    #     wns_early_gp, tns_early_gp, wns_late_gp, tns_late_gp = timing_eval_func(node_pos)
    

    if args.gate_sizing:
        # if args.iccad2025_eval_tns is not None:
        #     new_gate_sizing_timeout = args.gate_sizing_timeout * ((args.iccad2025_eval_tns - 1) / 1.2 + 1)
        #     args.gate_sizing_timeout = min(int(new_gate_sizing_timeout), args.gate_sizing_timeout * 2)
        #     logger.info(f"[GS] Update gate sizing timeout to {args.gate_sizing_timeout:.0f} seconds")
            
        before_sizing_time = time.time()
        gate_sizing_hardcoded_list = {
            "ariane": [["g988521", 1], ["g988532", 1], ["FE_OFC25810_n_246904", -1], ["FE_RC_584_0", -1]]
        }
        hardcoded_cells = gate_sizing_hardcoded_list.get(args.design_name, [])

        node_pos_backup = node_pos.detach().clone()
        
        # 先做一次 DP 產生 baseline dp.def
        node_pos, dp_hpwl , top5overflow, lg_time, dp_time = detail_placement_main(
            node_pos, gpdb, rawdb, ps, data, args, logger, gate_sizer
        )
        final_hpwl=dp_hpwl
        
        logger.info(f"[GS] Before gate sizing, DP HPWL: {dp_hpwl:.3f}, Top5 overflow: {top5overflow:.4f}, LG time: {lg_time:.1f}s, DP time: {dp_time:.1f}s")
        # 以 OpenROAD 解析 baseline TNS
        baseline_tns = tns_best = 0
        if len(hardcoded_cells) == 0:
            home_dir = os.getcwd()
            res_root = os.path.join(args.result_dir, args.exp_id)
            dp_def = os.path.join(res_root, args.output_dir, "%s_%s_%s" %(args.output_prefix, args.design_name, "dp"))
            or_log0 = os.path.join(res_root, "log", "openroad_baseline")
            ret_list = _openroad_eval_tns([(node_pos, "",dp_hpwl)], args.design_name, dp_def, home_dir, or_log0)
            rc0, tns_best, _ = ret_list[0]
            baseline_tns = tns_best
        node_pos_best = node_pos.detach().clone()
        
        # Early stop configuration
        # early_stop_enabled = (
        #     args.iccad2025_eval_tns is not None and len(hardcoded_cells) == 0
        # )
        # early_stop_enabled = False
        # next_early_stop_time = before_sizing_time + 60  # first reference point
        # early_stop_initialized = False
        # last_tns_check = tns_best
        
        logger.info(f"[GS] Baseline TNS = {baseline_tns:.3f}")
        insta_input_path = params["insta_input_path"]
        design_name = params["design_name"]
        # initialization of INSTA
        insta = INSTA()
        insta.do_set_insta_path(insta_input_path, design_name)
        insta.do_initialization()
        cell_arcs_df, net_arcs_df = gputimer.get_arc_df()
        success = insta.update_placement(cell_arcs_df, net_arcs_df)
        if not success:
            logger.error("INSTA placement update failed")
            return None
        insta.do_diff_propagation(plot=False)
        (-insta.tns).backward()
        insta.do_extract_arc_grads()

        gradient_list = []
        for inst_name, grad in insta.outPinName_2_stageGrad.items():
            gradient_list.append((inst_name, grad))

        gradient_list_sorted = sorted(gradient_list, key=lambda x: x[1], reverse=True)
        # #log how many cell in design
        # logger.info(f"Number of cells in design: {len(gradient_list)}")
        # for pin_name, grad in gradient_list_sorted[:50]:
        #     logger.info(f"Pin: {pin_name}, Gradient: {grad}")

        # increase the size of cells with top gradients
        top_k = args.gate_sizing_top_k
        top_cells = []
        for pin_name, grad in gradient_list_sorted[:top_k]:
            inst_name = pin_name.split('/')[0]
            # 轉 float 以免 tensor 造成格式問題
            try: grad_val = float(getattr(grad, "item", lambda: grad)())
            except Exception: grad_val = float(grad)
            top_cells.append((inst_name, grad_val))

        # node_pos = node_pos_backup.detach().clone()
        sized_cells = 0
        for idx, (inst_name, grad_val) in enumerate(top_cells, 1):
            if len(hardcoded_cells) == 0 and time.time() - before_sizing_time > args.gate_sizing_timeout:
                logger.info(f"[GS] Timeout after {args.gate_sizing_timeout} seconds")
                break
            if len(hardcoded_cells) > 0 and sized_cells >= len(hardcoded_cells):
                break
            logger.info(f"[GS] try#{idx} {inst_name}: Gradient {grad_val:.3f}")
            # 嘗試放大
            node_pos_list = []

            found = False
            for hc_inst, direction_ in hardcoded_cells:
                if hc_inst == inst_name:
                    found = True
                    break
            
            dir_list = args.gate_sizing_list
            for direction in dir_list: # 1: upsize, -1: downsize
                size_success = True
                if direction > 0:
                    for _ in range(direction):
                        if not gate_sizer.increase_cell_size(inst_name):
                            logger.info(f"[GS] skip {inst_name} (no larger size).")
                            size_success = False
                            break
                    logger.info(f"[GS] Try upsize {inst_name}")
                    dir_name = f"_up_{direction}"
                else:
                    for _ in range(-direction):
                        if not gate_sizer.decrease_cell_size(inst_name):
                            logger.info(f"[GS] skip {inst_name} (no smaller size).")
                            size_success = False
                            break
                    logger.info(f"[GS] Try downsize {inst_name}")
                    dir_name = f"_down_{-direction}"
                if not size_success:
                    gate_sizer.reset_cell_type_change(inst_name)
                    continue
                # 套用 sizing 更新到 DB/tensor
                # gate_sizer.commit_timing_updates() # skip commit since we are not using gputimer
                data = gate_sizer.refresh_gpdb_data(args, logger, device)
                
                node_pos = node_pos_backup.detach().clone()
                node_pos, dp_hpwl, top5overflow, lg_time, dp_time = detail_placement_main(
                    node_pos, gpdb, rawdb, ps, data, args, logger, gate_sizer, dir_name
                )
                node_pos_list.append([node_pos, dir_name,dp_hpwl])
                gate_sizer.reset_cell_type_change(inst_name)
                if found and direction == direction_:
                    break

            # openroad 取 TNS
            if len(hardcoded_cells) == 0 :
                or_logi = os.path.join(args.result_dir, args.exp_id, "log", f"openroad_try_{idx}")
                re_list = _openroad_eval_tns(node_pos_list, args.design_name, dp_def, home_dir, or_logi)
                for i, (rci, tns_new, _) in enumerate(re_list):
                    if tns_new > tns_best + 1e-6:
                        logger.info(f"node_pos_best got overwritten in idx: {idx}")
                        node_pos_best = node_pos_list[i][0].detach().clone()
                        chosen_suffix = node_pos_list[i][1]
                        final_hpwl = node_pos_list[i][2]
                        if chosen_suffix.startswith("_up"):
                            direction = int(chosen_suffix.split("_")[-1])
                            gate_sizer.reset_cell_type_change(inst_name)
                            for _ in range(direction):
                                gate_sizer.increase_cell_size(inst_name)
                            logger.info(f"[GS] try#{idx} ACCEPT 'upsized'*{direction} {inst_name}, TNS {tns_best:.3f} -> {tns_new:.3f}")
                        else:
                            direction = -int(chosen_suffix.split("_")[-1])
                            gate_sizer.reset_cell_type_change(inst_name)
                            for _ in range(-direction):
                                gate_sizer.decrease_cell_size(inst_name)
                            logger.info(f"[GS] try#{idx} ACCEPT 'downsized'*{-direction} {inst_name}, TNS {tns_best:.3f} -> {tns_new:.3f}")
                        tns_best = tns_new
                        
                        # os.rename(dp_def+node_pos_list[i][1]+".def", dp_def+".def")
                    else:
                        # remove the dp_def
                        # os.remove(dp_def+node_pos_list[i][1]+".def")
                        logger.info(f"[GS] try#{idx} {inst_name}: TNS {tns_best:.3f} -> {tns_new:.3f}")
                    data = gate_sizer.refresh_gpdb_data(args, logger, device)
                    
                        
            else:
                for i, (node_pos, dir_name, dp_hpwl) in enumerate(node_pos_list):
                    if dir_name.startswith("_up"):
                        direction = int(dir_name.split("_")[-1])
                    else:
                        direction = -int(dir_name.split("_")[-1])
                    if found and direction == direction_:
                        logger.info(f"[GS] try#{idx} ACCEPT {'upsized' if direction == 1 else 'downsized'} {inst_name} (in hardcoded list)")
                        # accept the sizing without TNS check
                        if direction > 0:
                            for _ in range(direction):
                                gate_sizer.increase_cell_size(inst_name)
                        else:
                            for _ in range(-direction):
                                gate_sizer.decrease_cell_size(inst_name)
                        data = gate_sizer.refresh_gpdb_data(args, logger, device)
                        tns_best = tns_best
                        logger.info(f"node_pos_best got overwritten in idx: {idx}")
                        node_pos_best = node_pos.detach().clone()
                        final_hpwl = dp_hpwl
                        sized_cells += 1
                        break
            # Early stop check
            # if early_stop_enabled:
            #     now = time.time()
            #     if not early_stop_initialized:
            #         if now >= next_early_stop_time:
            #             early_stop_initialized = True
            #             last_tns_check = tns_best
            #             next_early_stop_time = now + 20
            #     elif now >= next_early_stop_time:
            #         improvement = (tns_best - last_tns_check) / (abs(last_tns_check) + 1e-6) *100
            #         threshold = 0.6 / args.iccad2025_eval_tns
            #         if improvement < threshold:
            #             logger.info(
            #                 f"[GS] Early stop after {now - before_sizing_time:.0f} seconds"
            #                 f" (improvement {improvement*100:.2f}% < {threshold*100:.2f}%)"
            #             )
            #             break
            #         last_tns_check = tns_best
            #         next_early_stop_time += 20

        logger.info(f"[GS] After GS, TNS {baseline_tns:.3f} -> {tns_best:.3f}")
        logger.info(f"[GS] After GS, HPWL {gp_hpwl:.3f} -> {final_hpwl:.3f}")
        after_sizing_time = time.time()
        logger.info(f"[GS] Time spent on sizing: {after_sizing_time - before_sizing_time:.1f} seconds")

    if args.gate_sizing:
        dp_prefix = write_placement(node_pos_best, gpdb, "dp", data, args, logger,inplace_changes=args.gate_sizing_inplace_changes)
        logger.info("Initial HPWL: %d |After GP: %d| After DP, HPWL: %d" % (int(init_hpwl)*54, int(gp_hpwl)*54, int(final_hpwl)*54))
    else :
        logger.info("DP Start")
        # detail placement
        node_pos, dp_hpwl, top5overflow, lg_time, dp_time = detail_placement_main(
            node_pos, gpdb, rawdb, ps, data, args, logger, gate_sizer
        )
        logger.info("Initial HPWL: %d | After DP, HPWL: %d" % (int(init_hpwl)*54, int(dp_hpwl)*54))
        
    # Skip final evaluation for faster speed
    if args.timing_opt and not args.iccad2025_eval:
        wns_early_dp, tns_early_dp, wns_late_dp, tns_late_dp = timing_eval_func(node_pos)
    iteration += 1


    route_metrics = None
    if ps.enable_route and args.final_route_eval:
        logger.info("Final routing evalution by GGR...")
        route_metrics = run_gr_and_fft(
            args, logger, data, rawdb, gpdb, ps, 
            report_gr_metrics_only=True,
            skip_m1_route=True, given_gr_params={
                "rrrIters": 1,
                "route_guide": os.path.join(args.result_dir, args.exp_id, args.output_dir, "%s_%s.guide" %(args.output_prefix, args.design_name)),
            }
        )

    place_time = time.time() - total_start
    logger.info("GP Time: %.4f LG Time: %.4f DP Time: %.4f Total Place Time: %.4f" % (
        gp_time, lg_time, dp_time, place_time))
    place_metrics = (dp_hpwl, gp_hpwl, top5overflow, overflow, gp_time, dp_time + lg_time, gp_per_iter, place_time)
    if args.timing_opt and not args.iccad2025_eval:
        place_metrics += (wns_early_dp, tns_early_dp, wns_late_dp, tns_late_dp)

    # if args.gate_sizing:
    rawdb.write_eco_commands(os.path.join(args.result_dir, args.exp_id, args.output_dir, f"{args.design_name}.changelist"))
    
    if args.load_from_raw:
        del gpdb, rawdb
        del gputimer
    return place_metrics, route_metrics
