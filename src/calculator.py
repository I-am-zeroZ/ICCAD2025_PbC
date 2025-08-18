import torch
from utils import *
from .param_scheduler import ParamScheduler
from .core import merged_wl_loss_grad, merged_wl_loss_grad_timing

def apply_precond(mov_node_pos: torch.Tensor, ps: ParamScheduler, args):
    if not args.use_precond:
        return
    mov_node_pos.grad /= ps.precond_weight
    return mov_node_pos.grad


def calc_obj_and_grad(
    mov_node_pos,
    logger=None,
    constraint_fn=None,
    route_fn=None,
    mov_node_size=None,
    expand_ratio=None,
    init_density_map=None,
    density_map_layer=None,
    conn_fix_node_pos=None,
    ps=None,
    data=None,
    args=None,
    merged_forward_backward=True,
):
    mov_lhs, mov_rhs = data.movable_index
    mov_node_pos = constraint_fn(mov_node_pos)
    conn_node_pos = mov_node_pos[mov_lhs:mov_rhs, ...]
    conn_node_pos = torch.cat([conn_node_pos, conn_fix_node_pos], dim=0)

    assert merged_forward_backward
    if merged_forward_backward:
        if mov_node_pos.grad is not None:
            mov_node_pos.grad.zero_()
        else:
            mov_node_pos.grad = torch.zeros_like(mov_node_pos).detach()

        if ps.use_route_force and ps.start_route_opt:
            mov_route_grad, mov_congest_grad, mov_pseudo_grad = route_fn(
                mov_node_pos, mov_node_size, expand_ratio, constraint_fn
            )
            mov_node_pos.grad += mov_route_grad * ps.route_weight
            mov_node_pos.grad += mov_congest_grad * ps.congest_weight
            mov_node_pos.grad += mov_pseudo_grad * ps.pseudo_weight

        wl_loss, conn_node_grad_by_wl = merged_wl_loss_grad(
            conn_node_pos, data.pin_id2node_id, data.pin_rel_cpos,
            data.node2pin_list, data.node2pin_list_end,
            data.hyperedge_list, data.hyperedge_list_end, data.net_mask, 
            data.hpwl_scale, ps.wa_coeff, args.deterministic
        )
        mov_node_pos.grad[mov_lhs:mov_rhs] += conn_node_grad_by_wl[mov_lhs:mov_rhs]

        if ps.enable_timing:
            wl_loss_timing, conn_node_grad_by_timing = merged_wl_loss_grad_timing(
                conn_node_pos, data.gputimer.timing_pin_weight,
                data.pin_id2node_id, data.pin_rel_cpos,
                data.node2pin_list, data.node2pin_list_end, data.hyperedge_list, data.hyperedge_list_end,
                data.net_mask, data.net_weight, data.hpwl_scale, ps.wa_coeff, args.deterministic
            )
            mov_node_pos.grad[mov_lhs:mov_rhs] += conn_node_grad_by_timing[mov_lhs:mov_rhs]
            wl_loss += wl_loss_timing
            
        if ps.enable_sample_force:
            if ps.iter > 3 and ps.iter % 20 == 0:
                # ps.iter > 3 for warmup
                density_loss, _, node_grad_by_density = density_map_layer.merged_density_loss_grad(
                    mov_node_pos, mov_node_size, init_density_map, calc_overflow=False
                )
                ps.force_ratio = (
                    ps.density_weight * node_grad_by_density[mov_lhs:mov_rhs].norm(p=1) / 
                    conn_node_grad_by_wl[mov_lhs:mov_rhs].norm(p=1)
                ).clamp_(max=10)
                mov_node_pos.grad += node_grad_by_density * ps.density_weight
            else:
                density_loss = 0.0
            if (ps.iter > 3 and ps.recorder.force_ratio[-1] > 1e-2) or ps.iter > 100:
                # no longer enable sampling back
                ps.enable_sample_force = False
        else:
            density_loss, _, node_grad_by_density = density_map_layer.merged_density_loss_grad(
                mov_node_pos, mov_node_size, init_density_map, calc_overflow=False
            )
            mov_node_pos.grad += node_grad_by_density * ps.density_weight

        if ps.zero_macro_grad:
            mov_node_pos.grad[mov_lhs:mov_rhs].masked_fill_(data.is_mov_macro[mov_lhs:mov_rhs].unsqueeze(1), 0)
            
        # incremental displacement cost
        displacement = torch.norm(abs(mov_node_pos[mov_lhs:mov_rhs] - data.ori_mov_node_pos[mov_lhs:mov_rhs]))
        # logger.info(f"Displacement in calc_obj_&_grad: {displacement.item()}")
        
        # Weighted displacement gradient
        # original formulation:
        # grad = torch.zeros_like(x_new)
        # grad[x_new > x_original] = 1
        # grad[x_new < x_original] = -1
        def weighted_displacement_grad(x_new, x_original, gamma):
            # Compute displacement delta
            delta = x_new - x_original
            
            # For each coordinate dimension, apply weighted average formulation
            # This creates a smooth approximation of the sign function
            inv_gamma = 1.0 / gamma
            
            # Use numerically stable computation to avoid overflow
            # Instead of computing exp(x) and exp(-x) directly, use tanh which is more stable
            # tanh(x) = (exp(x) - exp(-x)) / (exp(x) + exp(-x))
            # This is equivalent to our original formulation but numerically stable
            scaled_delta = delta * inv_gamma
            
            # Clamp the input to tanh to prevent extreme values
            # tanh saturates at ±1 for large inputs, so clamping at ±10 is safe
            clamped_delta = torch.clamp(scaled_delta, min=-10.0, max=10.0)
            
            # Use torch.tanh for numerical stability
            grad = torch.tanh(clamped_delta)
            return grad
            
        dis_grad = weighted_displacement_grad(mov_node_pos[mov_lhs:mov_rhs], 
                                                      data.ori_mov_node_pos[mov_lhs:mov_rhs], 
                                                      args.displacement_weight_gamma)
        mov_node_pos.grad[mov_lhs:mov_rhs] += dis_grad * ps.displacement_weight

        grad = apply_precond(mov_node_pos, ps, args)
        loss = wl_loss + ps.density_weight * density_loss + ps.displacement_weight * displacement

    return loss, grad

