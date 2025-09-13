from .get_design_params import get_single_design_params, get_custom_design_params, get_custom_json_params
from typing import Tuple, Dict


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
        print(f"Set design params, tinit: {tinit}, disp: {disp}, dens: {dens}, tstart: {tstart_int}")
    # -------------------------
    # ac97_top
    # -------------------------
    if args.design_name == "ac97_top":
        def pick_scenario(alpha: float, beta: float, gamma: float) -> int:
            """
            回傳 {1,2,3,4,5,6} 之一。
            規則：
            1) 先用本檔 ac97_top_sweep_6 的「情況5 vs 情況6」實測差異做切換門檻：
                Δ = (ΔTNS%, ΔWL%, ΔPower%) = (-3.36, -0.06, +5.45)
                若  beta*ΔPower + alpha*ΔTNS + gamma*ΔWL > 0  → 選 5
            2) 否則以 α/γ 決定 1/2/3/4/6：
                α/γ > 10      → 1
                3 < α/γ ≤ 10  → 2
                α/γ < 0.1     → 4
                0.1 ≤ α/γ < 1/3 → 3
                其餘           → 6
            備註：本函式的門檻來自 ac97_top_sweep_6 + 你的全域基準；若數據更新請同步更新 Δ。
            """
            # --- Step 1: 情況5 vs 情況6 的切換門檻（由實測差異推導） ---
            d_tns, d_wl, d_pwr = -3.36, -0.06, 5.45  # (%)
            score_diff_5_vs_6 = beta*d_pwr + alpha*d_tns + gamma*d_wl
            if score_diff_5_vs_6 > 0:
                return 5

            # --- Step 2: 依 α/γ 決定 1/2/3/4/6 ---
            # 避免除以零
            if gamma == 0 and alpha == 0:
                r = 1.0  # 無偏，落入 balanced
            elif gamma == 0:
                r = float('inf')  # 全由 α 主導 → 大於任何門檻
            else:
                r = alpha / gamma

            if r >= 10:
                return 1
            if r >= 2.0:
                return 2
            if r < 0.1:
                return 4
            if r < (1/3):
                return 3
            return 6        
        
        _SCENARIO_PARAMS = {
            1: (0.003, 0.005, 5e-5, 100),  # TIMING_INIT_WEIGHT, DISPLACE_WEIGHT, DENSITY_WEIGHT, TIMING_START_ITER
            2: (0.003, 0.005, 5e-5, 100),
            3: (0.003, 0.005, 5e-5, 100),
            4: (0.003, 0.005, 5e-5, 100),
            5: (0.003, 0.007, 5e-5,  70),  # Power-heavy
            6: (0.003, 0.005, 5e-5, 100),  # Balanced
        }
        sid = pick_scenario(alpha, beta, gamma)
        tinit, disp, dens, tstart = _SCENARIO_PARAMS[sid]
        set_params(tinit, disp, dens, tstart)
        

    # -------------------------
    # aes
    # -------------------------
    elif args.design_name == "aes":
        _A_COEF = 1.5900
        _B_COEF = 0.0371

        # Power-heavy 的「遠大於」門檻（僅做標籤用；1/2/5/6 參數相同）
        _POWER_DOM_FACTOR = 3.0

        def pick_scenario(alpha: float, beta: float, gamma: float) -> int:
            """
            回傳 {1,2,3,4,5,6} 之一，對應你定義的六種情境（AES 專屬版）。
            注意：依你目前決策，情況 1/2/5/6 參數相同；3/4 參數相同。
            """
            a, b, g = float(alpha), float(beta), float(gamma)

            # --- Step 1: 先判斷是否落在 WL 區域（使用 AES 實測推導的線性分界） ---
            # WL region iff gamma > 1.5900*alpha + 0.0371*beta
            if g > _A_COEF * a + _B_COEF * b:
                # --- Step 2A: WL 區域內用 α/γ 細分為 情況4(極重WL) 或 情況3(重WL) ---
                if g == 0.0:
                    r = float("inf")  # 不會進到這裡，但完整性保留
                else:
                    r = a / g
                if r <= 0.1:
                    return 4  # 極重 WL
                else:
                    return 3  # 重 WL

            # --- Step 2B: 非 WL 區域 → 視作 TNS/Power 區，純做情境標籤（參數相同） ---
            # 先判斷是否 Power-heavy（僅標籤用途；參數仍與 1/2/6 相同）
            if b >= _POWER_DOM_FACTOR * max(a, g):
                return 5  # Power-heavy（標籤）

            # 再用 α/γ 比例標籤 1/2/6（參數相同）
            if g == 0.0 and a == 0.0:
                r = 1.0  # 無偏，視作 balanced
            elif g == 0.0:
                r = float("inf")
            else:
                r = a / g

            if r >= 10.0:
                return 1  # 極重 TNS
            if r >= 2.0:
                return 2  # 重 TNS
            return 6       # Balanced

        # 你目前決定採用的參數（四元組：tinit, disp, dens, tstart）
        _SCENARIO_PARAMS: Dict[int, Tuple[float, float, float, int]] = {
            1: (5.3, 5e-4, 7e-5, 7),   # 情況1
            2: (5.3, 5e-4, 7e-5, 7),   # 情況2
            3: (1e-4, 0.05, 7e-5, 3),  # 情況3
            4: (1e-4, 0.05, 7e-5, 3),  # 情況4
            5: (5.3, 5e-4, 7e-5, 7),   # 情況5
            6: (5.3, 5e-4, 7e-5, 7),   # 情況6
        }
        
        sid = pick_scenario(alpha, beta, gamma)
        tinit, disp, dens, tstart = _SCENARIO_PARAMS[sid]
        set_params(tinit, disp, dens, tstart)

    # -------------------------
    # aes_cipher_top
    # NOTE: the provided 4th values look like density weights (7e-6, 3e-6, 7e-5),
    #       but the header says TIMING_START_ITER. I assume start_iter = 7 / 3 / 7.
    # -------------------------
    elif args.design_name == "aes_cipher_top":

        _AES_CIPHER_TOP_PARAMS = {
            1: (2.55, 3e-4, 7e-6, 10),   # 情況1：極重 TNS
            2: (2.55, 3e-4, 7e-6, 10),   # 情況2：重 TNS（同情況1）
            3: (5.30, 1e-3, 3e-6, 700),  # 情況3：HPWL-heavy
            4: (5.30, 1e-3, 3e-6, 700),  # 情況4：同 3
            5: (5.30, 1e-3, 3e-6, 700),  # 情況5：同 3（不特別處理 power 主宰）
            6: (5.30, 1e-3, 3e-6, 700),  # 情況6：同 3（balanced 亦用此組，照你的指定）
        }

        def pick_scenario(alpha: float, beta: float, gamma: float) -> int:
            """回傳 {1,2,3,4,5,6} 之一（aes_cipher_top 專用）。
            只以 α/γ 做切換；因 3/4/5/6 參數相同，落入 else 一律回傳 3。
            """
            # 避免除以零
            if gamma == 0.0:
                if alpha <= 0.0:
                    return 3  # 無明確偏好 → 走 HPWL-heavy 組（你指定 3/4/5/6 同參）
                return 1      # 全由 α 主導 → 視為極重 TNS

            r = alpha / gamma  # 相對權重
            if r >= 10.0:
                return 1
            if r >= 1.0:
                return 2
            return 3  # 其餘（含 3/4/5/6 的全部情境）
        
        sid = pick_scenario(alpha, beta, gamma)
        tinit, disp, dens, tstart = _AES_CIPHER_TOP_PARAMS[sid]
        set_params(tinit, disp, dens, tstart)

    # -------------------------
    # des
    # -------------------------
    elif args.design_name == "des":

        def pick_scenario_des(alpha: float, beta: float, gamma: float) -> int:
            """
            回傳 {1,2,3,4,5,6} 之一（DES 專用）。
            規則根據你的 des_sweep.csv + des_sweep_6.csv，且以固定全域基準(HPWL=6,105,348; TNS=-2049.19; Power=1.58e-02)重算得出：
            - 情況1/2：TNS 極重/偏重 → 大 TINIT + 超早 TSTART
            - 情況3/4：WL 偏重/極重 → 小 TINIT + 較早 TSTART(≈70–100) + 偏大 DISPLACE
            - 情況5/6：Power-heavy 與 Balanced 目前同參數同分數 → 以 β 相對優勢作備援分流

            備註：
            - 目前在你的數據上，「Power-heavy 與 Balanced 的最佳解」相同，故 5 vs 6 的差異只在標籤，不影響實際參數。
            - 如未來數據更新，建議把 5 vs 6 的 Δ向量直接帶入，改回實測分數差分流。
            """
            # --- input 清理 ---
            alpha = max(alpha, 0.0)
            beta  = max(beta,  0.0)
            gamma = max(gamma, 0.0)

            # --- Step 1: 情況5 vs 情況6 的備援分流（目前兩者同參數同分數） ---
            # 由於 S5 與 S6 在當前 DES 數據上最佳點相同，Δ=(0,0,0) → 無法用實測差分流。
            # 採用 β 相對優勢門檻：若 beta 足以主導，先標記為 5，否則交給 α/γ 規則 → 6/其他
            # 你可依偏好把 TAU_BETA 調為 0.5～2（越小越容易選 5）
            TAU_BETA = 1.0
            if (alpha + gamma) == 0.0:
                # 只有β有權重 → 視為 Power-heavy
                return 5
            if beta >= TAU_BETA * (alpha + gamma):
                return 5  # Power 明顯主導 → 5

            # --- Step 2: 依 α/γ 決定 1/2/3/4/6 ---
            if gamma == 0.0:
                r = float('inf') if alpha > 0 else 1.0  # 無WL權重時視為TNS線
            else:
                r = alpha / gamma

            if r >= 10.0:
                return 1  # TNS 極重
            if r >= 2.0:
                return 2  # TNS 偏重
            if r < 0.1:
                return 4  # WL 極重
            if r < (1.0/3.0):
                return 3  # WL 偏重
            return 6      # Balanced

        # 對應的 DES 參數表（TIMING_INIT_WEIGHT, DISPLACE_WEIGHT, DENSITY_WEIGHT, TIMING_START_ITER）
        _SCENARIO_PARAMS_DES = {
            1: (5.3,   5e-4,  7e-5,  1),    # TNS 極重
            2: (5.3,   5e-4,  7e-5,  1),    # TNS 偏重
            3: (0.003, 0.007, 5e-5, 70),    # WL 偏重（新數據：小 TINIT + 早開 + 大 DISP）
            4: (0.001, 0.005, 5e-5, 100),   # WL 極重（新數據）
            5: (0.003, 0.007, 5e-5, 70),    # Power-heavy（與 6 同參數；以 β 門檻分流）
            6: (0.003, 0.007, 5e-5, 70),    # Balanced（新數據）
        }

        sid = pick_scenario_des(alpha, beta, gamma)
        tinit, disp, dens, tstart = _SCENARIO_PARAMS_DES[sid]
        set_params(tinit, disp, dens, tstart)
        
    elif args.design_name == "pci_bridge32":
        def pick_scenario(alpha: float, beta: float, gamma: float, margin: float = 1.0) -> int:
            """
            回傳 {1,2,3,4,5,6} 之一。
            規則：
            1) 先用 sweep_6 的「情況5 vs 情況6」實測差異做切換門檻：
                dT = +3.361525965771662    # ΔTNS%: Balanced - Power-heavy
                dW = +11.49817146445747     # ΔHPWL%: Balanced - Power-heavy
                dP = +2.34375               # ΔPower%: Power-heavy - Balanced
                若  beta*dP > margin*(alpha*dT + gamma*dW)  → 選 5
                （margin>1 代表加入安全緩衝，預設 1.0 不加緩衝）
            2) 否則以 α/γ 決定 1/2/3/4/6：
                α/γ > 10      → 1
                3 < α/γ ≤ 10  → 2
                α/γ < 0.1     → 4
                0.1 ≤ α/γ < 1/3 → 3
                其餘           → 6 (Balanced)
            備註：dT/dW/dP 來自 pci_bridge32_sweep_6（全域基準計算）；若數據更新，請同步更新常數。
            """
            # --- 情況5 vs 情況6 的切換門檻（由實測差異推導） ---
            dT = 3.361525965771662
            dW = 11.49817146445747
            dP = 2.34375

            a = float(alpha)
            b = float(beta)
            g = float(gamma)
            eps = 1e-12

            # Step 1: 要不要改用「情況5（Power-heavy）」？
            #         beta*dP > margin*(alpha*dT + gamma*dW)
            if b * dP > margin * (a * dT + g * dW):
                return 5

            # Step 2: 依 α/γ 分流
            if g <= eps and a > eps:
                return 1  # α/γ → +inf：極重 TNS
            if a <= eps and g > eps:
                return 4  # α/γ → 0：極重 WL

            r = a / (g + eps)  # α/γ
            if r >= 10:
                return 1
            if r >= 2.0:
                return 2
            if r < 0.1:
                return 4
            if r < (1.0/3.0):
                return 3
            return 6  # Balanced


        # 參數表：TIMING_INIT_WEIGHT, DISPLACE_WEIGHT, DENSITY_WEIGHT, TIMING_START_ITER
        # 來源：pci_bridge32_sweep_6（全域基準 Δ%），並結合你先前的掃描行為
        _SCENARIO_PARAMS = {
            1: (0.001, 0.007, 5e-5, 100),  # 情況1：極重 TNS（α/γ>10）——實測 TNS 極值點
            2: (0.001, 0.007, 5e-5, 100),  # 情況2：偏重 TNS（α/γ>3）  ——與(1)相同更穩健
            3: (0.001, 0.005, 5e-5, 200),  # 情況3：偏重 WL（α/γ<1/3）——本檔 ΔHPWL% Top 點
            4: (0.001, 0.005, 5e-5, 200),  # 情況4：極重 WL（α/γ<1/10）
            5: (0.001, 9.0,   5e-5,   9),  # 情況5：重 Power（β≫α,γ）  ——本檔 ΔPower% Top 點
            6: (0.001, 0.007, 5e-5, 100),  # 情況6：Balanced（其他）   ——三指標同步佳
        }

        sid = pick_scenario(alpha, beta, gamma, margin=1.0)
        tinit, disp, dens, tstart = _SCENARIO_PARAMS[sid]
        set_params(tinit, disp, dens, tstart)
        
    else: 
        if r>=3.0:
            tinit=0.05 
            disp=0.0005
            dens=7e-5
            tstart=10
            set_params(tinit, disp, dens, tstart)
        elif r<= 1/3.0:
            tinit=0.001
            disp=0.005
            dens=5e-5
            tstart=100
            set_params(tinit, disp, dens, tstart)
        else:
            tinit=0.003
            disp=0.007
            dens=5e-5
            tstart=100
            set_params(tinit, disp, dens, tstart)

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
        args.gate_sizing_timeout = 80
    elif args.design_name in ["aes"]:
        # args.density_weight = 1e-5
        # args.timing_start_iter = 10
        args.gate_sizing_list = [1, -1]
        args.num_bin_x, args.num_bin_y = 1024, 1024
        args.target_density = 1.0
        args.gate_sizing_timeout = 90
    elif args.design_name in ["aes_cipher_top"]:
        # args.density_weight = 1e-5
        # args.timing_start_iter = 10
        args.num_bin_x, args.num_bin_y = 1024, 1024
        args.target_density = 1.0
        args.gate_sizing_timeout = 160
    elif args.design_name in ["des"]:
        args.num_bin_x, args.num_bin_y = 1024, 1024
        args.target_density = 1.0
        args.gate_sizing_timeout = 170
    elif args.design_name in ["pci_bridge32"]:
        args.num_bin_x, args.num_bin_y = 1024, 1024
        args.target_density = 1.0
        args.gate_sizing_timeout = 60
    else:
        args.num_bin_x = args.num_bin_y = 1024
        args.target_density = 1.0
        print(f"Design {args.design_name} not found in the default settings, using default settings: num_bin_x = {args.num_bin_x}, num_bin_y = {args.num_bin_y}, target_density = {args.target_density}")
        
    args = apply_iccad2025_rules(args)
    return args