from .get_design_params import get_single_design_params, get_custom_design_params, get_custom_json_params


def find_design_params(args, logger, placement=None):
    if args.custom_path != "":
        params = get_custom_design_params(args)
    elif args.custom_json != "":
        params = get_custom_json_params(args, logger)
    else:
        params = get_single_design_params(
            args.dataset_root, args.dataset, args.design_name, placement
        )
    setup_given_solution(args, logger, params, placement)
    log_design_params(logger, params)
    setup_design_args(args)
    return params


def setup_given_solution(args, logger, params, placement=None):
    if placement is not None:
        args.given_solution = placement
    if args.given_solution != "":
        placement = args.given_solution
        logger.info("Find given placement solution: %s" % placement)
        if ".pl" in placement:
            if "pl" in params.keys():
                logger.info("Overwrite pl file %s by %s" % (params["pl"], placement))
            params["pl"] = placement
        elif ".def" in placement:
            if "def" in params.keys():
                logger.info("Overwrite def file %s by %s" % (params["def"], placement))
            params["def"] = placement


def log_design_params(logger, params: dict):
    content = "Design Info:\n"
    num_items = 0
    if "benchmark" in params.keys():
        content += f"benchmark: {params['benchmark']}\n"
        num_items += 1
    if "design_name" in params.keys():
        content += f"design_name: {params['design_name']}\n"
        num_items += 1
    for key, value in params.items():
        if key == "design_name" or key == "benchmark":
            continue
        content += f"{key}: {value}"
        if num_items < len(params) - 1:
            content += "\n"
        num_items += 1
    logger.info(content)

# === Add this helper near the top-level (e.g., below imports or above setup_design_args) ===
def apply_iccad2025_rules(args):
    """
    Override (per design) TIMING_INIT_WEIGHT / DISPLACE_WEIGHT / DENSITY_WEIGHT / TIMING_START_ITER
    based on ICCAD 2025 evaluation weights:
      alpha = args.iccad2025_eval_tns
      beta  = args.iccad2025_eval_power
      gamma = args.iccad2025_eval_hpwl
    """
    # Only when ICCAD eval mode is relevant
    if not hasattr(args, "iccad2025_eval"):
        return args

    # Fallback to 1.0 if None
    alpha = float(args.iccad2025_eval_tns  if args.iccad2025_eval_tns  is not None else 1.0)
    beta  = float(args.iccad2025_eval_power if args.iccad2025_eval_power is not None else 1.0)
    gamma = float(args.iccad2025_eval_hpwl if args.iccad2025_eval_hpwl is not None else 1.0)

    r = (alpha / gamma) if gamma != 0 else float("inf")
    beta_dominant = (beta > alpha and beta > gamma)

    def set_params(tinit, disp, dens, tstart):
        args.timing_init_weight = float(tinit)
        args.displacement_weight = float(disp)
        args.density_weight = float(dens)
        # guard for non-integer accidental values in start_iter
        tstart_int = int(round(tstart)) if tstart >= 1 else int(0)
        args.timing_start_iter = tstart_int

    # -------------------------
    # ac97_top
    # -------------------------
    if args.design_name == "ac97_top":
        if beta_dominant:
            set_params(1e-4, 7e-4, 1e-6, 100)
        elif r > 3:
            set_params(1e-4, 0.01, 1e-6, 50)
        elif r < 0.1:  # r < 1/10
            set_params(1e-4, 0.001, 1e-6, 50)
        elif r < (1.0/3.0):
            set_params(1e-4, 0.001, 1e-6, 50)
        else:
            set_params(1e-4, 0.01, 1e-6, 50)

    # -------------------------
    # aes
    # -------------------------
    elif args.design_name == "aes":
        if beta_dominant:
            set_params(5.3, 5e-4, 7e-5, 7)
        elif r > 3:
            set_params(5.3, 5e-4, 7e-5, 7)
        elif r < 0.1:  # r < 1/10
            set_params(1e-4, 0.05, 7e-5, 1)
        elif r < (1.0/3.0):
            set_params(1e-4, 0.07, 7e-5, 3)
        else:
            set_params(5.3, 5e-4, 7e-5, 7)

    # -------------------------
    # aes_cipher_top
    # NOTE: the provided 4th values look like density weights (7e-6, 3e-6, 7e-5),
    #       but the header says TIMING_START_ITER. I assume start_iter = 7 / 3 / 7.
    # -------------------------
    elif args.design_name == "aes_cipher_top":
        if beta_dominant:
            set_params(5.3, 500, 1e-3, 7)   # assumed start_iter=7
        elif r > 3:
            set_params(2.55, 10, 3e-4, 7)  # assumed start_iter=7
        elif r < (1.0/3.0):
            set_params(5.3, 700, 1e-3, 3)  # assumed start_iter=3
        else:
            set_params(2.55, 10, 3e-4, 7)  # assumed start_iter=7

    # -------------------------
    # des
    # -------------------------
    elif args.design_name == "des":
        if beta_dominant:
            set_params(5.3, 5e-4, 7e-5, 1)
        elif r > 3:
            set_params(5.3, 5e-4, 7e-5, 1)
        elif r < (1.0/3.0):
            set_params(0.01, 2e-4, 1e-3, 500)
        else:
            set_params(5.3, 5e-4, 7e-5, 1)

    return args


def setup_design_args(args):
    if args.design_name in ["adaptec1", "bigblue1"]:
        args.num_bin_x = args.num_bin_y = 512
        args.target_density = 1.0
    elif args.design_name in ["adaptec2", "adaptec3", "adaptec4", "bigblue2"]:
        args.num_bin_x = args.num_bin_y = 1024
        args.target_density = 1.0
    elif args.design_name in ["bigblue3", "bigblue4"]:
        args.num_bin_x = args.num_bin_y = 2048
        args.target_density = 1.0
    elif args.design_name in ["superblue1", "superblue3", "superblue4", "superblue5", "superblue16", "superblue18"]:
        args.num_bin_x = args.num_bin_y = 512
        args.target_density = 1.0
    elif args.design_name in ["superblue7", "superblue10"]:
        args.num_bin_x = args.num_bin_y = 1024
        args.target_density = 1.0
        args.start_iter = 150
    elif args.design_name in ["adaptec5"]:
        args.target_density = 0.5
        args.num_bin_x = args.num_bin_y = 1024
    elif args.design_name in ["newblue1"]:
        args.target_density = 0.8
        args.num_bin_x = args.num_bin_y = 512
    elif args.design_name in ["newblue2"]:
        args.target_density = 0.9
        args.num_bin_x = args.num_bin_y = 1024
    elif args.design_name in ["newblue3"]:
        args.target_density = 0.8
        args.num_bin_x = args.num_bin_y = 2048
    elif args.design_name in ["newblue4"]:
        args.target_density = 0.5
        args.num_bin_x = args.num_bin_y = 1024
    elif args.design_name in ["newblue5"]:
        args.target_density = 0.5
        args.num_bin_x = args.num_bin_y = 1024
    elif args.design_name in ["newblue6"]:
        args.target_density = 0.8
        args.num_bin_x = args.num_bin_y = 2048
    elif args.design_name in ["newblue7"]:
        args.target_density = 0.8
        args.num_bin_x = args.num_bin_y = 2048
    elif args.design_name in ["mgc_des_perf_1"]:
        args.num_bin_x = args.num_bin_y = 512
        args.target_density = 0.91
    elif args.design_name in ["mgc_fft_1"]:
        args.num_bin_x = args.num_bin_y = 512
        args.target_density = 0.835
    elif args.design_name in ["mgc_fft_2"]:
        args.num_bin_x = args.num_bin_y = 512
        args.target_density = 0.65
    elif args.design_name in ["mgc_fft_a"]:
        args.num_bin_x = args.num_bin_y = 512
        args.target_density = 0.5
    elif args.design_name in ["mgc_fft_b"]:
        args.num_bin_x = args.num_bin_y = 512
        args.target_density = 0.6
    elif args.design_name in ["mgc_matrix_mult_1"]:
        args.num_bin_x = args.num_bin_y = 512
        args.target_density = 0.802
    elif args.design_name in ["mgc_matrix_mult_2"]:
        args.num_bin_x = args.num_bin_y = 512
        args.target_density = 0.8
    elif args.design_name in ["mgc_matrix_mult_a"]:
        args.num_bin_x = args.num_bin_y = 512
        args.target_density = 0.6
    elif args.design_name in ["mgc_superblue12"]:
        args.num_bin_x, args.num_bin_y = 1024, 1024
        args.target_density = 0.65
    elif args.design_name in ["mgc_superblue14"]:
        args.num_bin_x, args.num_bin_y = 512, 512
        args.target_density = 0.56
    elif args.design_name in ["mgc_superblue19"]:
        args.num_bin_x, args.num_bin_y = 512, 512
        args.target_density = 0.53
    elif args.design_name in ["mgc_des_perf_a"]:
        args.num_bin_x, args.num_bin_y = 512, 512
        args.target_density = 0.429
    elif args.design_name in ["mgc_des_perf_b"]:
        args.num_bin_x, args.num_bin_y = 512, 512
        args.target_density = 0.497
    elif args.design_name in ["mgc_edit_dist_a"]:
        args.num_bin_x, args.num_bin_y = 512, 512
        args.target_density = 0.455
    elif args.design_name in ["mgc_matrix_mult_b"]:
        args.num_bin_x, args.num_bin_y = 512, 512
        args.target_density = 0.60
    elif args.design_name in ["mgc_matrix_mult_c"]:
        args.num_bin_x, args.num_bin_y = 512, 512
        args.target_density = 0.60
    elif args.design_name in ["mgc_pci_bridge32_a"]:
        args.num_bin_x, args.num_bin_y = 512, 512
        args.target_density = 0.384
    elif args.design_name in ["mgc_pci_bridge32_b"]:
        args.num_bin_x, args.num_bin_y = 512, 512
        args.target_density = 0.143
    elif args.design_name in ["mgc_superblue11_a"]:
        args.num_bin_x, args.num_bin_y = 512, 512
        args.target_density = 0.65
    elif args.design_name in ["mgc_superblue16_a"]:
        args.num_bin_x, args.num_bin_y = 512, 512
        args.target_density = 0.55
    elif args.design_name in ["ariane"]:
        args.gate_sizing_list = [1, -1]
        args.num_bin_x, args.num_bin_y = 1024, 1024
        args.target_density = 0.95
    elif args.design_name in ["ac97_top"]:
        args.num_bin_x, args.num_bin_y = 1024, 1024
        args.target_density = 1.0
    elif args.design_name in ["aes"]:
        # args.density_weight = 1e-5
        # args.timing_start_iter = 10
        args.gate_sizing_list = [1, -1]
        args.num_bin_x, args.num_bin_y = 1024, 1024
        args.target_density = 1.0
    elif args.design_name in ["aes_cipher_top"]:
        # args.density_weight = 1e-5
        # args.timing_start_iter = 10
        args.num_bin_x, args.num_bin_y = 1024, 1024
        args.target_density = 1.0
    elif args.design_name in ["des"]:
        args.num_bin_x, args.num_bin_y = 1024, 1024
        args.target_density = 1.0
    elif args.design_name in ["pci_bridge32"]:
        args.num_bin_x, args.num_bin_y = 1024, 1024
        args.target_density = 1.0
    else:
        args.num_bin_x = args.num_bin_y = 1024
        args.target_density = 1.0
        print(f"Design {args.design_name} not found in the default settings, using default settings: num_bin_x = {args.num_bin_x}, num_bin_y = {args.num_bin_y}, target_density = {args.target_density}")
        
    args = apply_iccad2025_rules(args)
    return args