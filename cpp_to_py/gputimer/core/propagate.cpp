
#include "GPUTimer.h"
#include "../db/GTDatabase.h" 

namespace gt {

void update_timing_cuda(index_type *level_list,
                        vector<int> level_list_end_cpu,
                        index_type *pin_forward_arc_list_end,
                        index_type *pin_forward_arc_list,
                        index_type *timing_arc_to_pin_id,
                        index_type *pin_backward_arc_list_end,
                        index_type *pin_backward_arc_list,
                        index_type *timing_arc_from_pin_id,
                        int *arc_types,
                        int *arc_id2test_id,
                        float *pinSlew,
                        float *pinLoad,
                        float *pinImpulse,
                        float *pinRootDelay,
                        float *pinAT,
                        float *pinRAT,
                        float *testRelatedAT,
                        float *testRAT,
                        float *testConstraint,
                        float *arcDelay,
                        float *pinAT_LSE,
                        float *pinAT_LSE_weight,
                        float *pinSlack_grad,
                        int *timing_arc_id_map,
                        index_type *at_prefix_pin,
                        index_type *at_prefix_arc,
                        index_type *at_prefix_attr,
                        float clock_period,
                        GPULutAllocator *d_allocator,
                        int num_pins,
                        int num_arcs,
                        bool deterministic,
                        bool gradient,
                        void *void_stream_sta,
                        void *void_stream_sta_LSE,
                        vector<std::string> pin_names);


void GPUTimer::update_timing(bool grad) {
    // timing_arc_from_pin_id and timing_arc_to_pin_id contains indexes for pin_names
    // src pin names and sink pin names can be accessed by pin_names[index]
    // Notes for clock latency integration into update_timing:
    // AT(to) += clk_latency(from);
    // RAT(to) += clk_latency(to);
    update_timing_cuda(level_list,
                       level_list_end_cpu,
                       pin_forward_arc_list_end,
                       pin_forward_arc_list,
                       timing_arc_to_pin_id,
                       pin_backward_arc_list_end,
                       pin_backward_arc_list,
                       timing_arc_from_pin_id,
                       arc_types,
                       arc_id2test_id,
                       pinSlew,
                       pinLoad,
                       pinImpulse,
                       pinRootDelay,
                       pinAT,
                       pinRAT,
                       testRelatedAT,
                       testRAT,
                       testConstraint,
                       arcDelay,
                       pinAT_LSE,
                       pinAT_LSE_weight,
                       pinSlack_grad,
                       timing_arc_id_map,
                       at_prefix_pin,
                       at_prefix_arc,
                       at_prefix_attr,
                       clock_period,
                       d_allocator,
                       num_pins,
                       num_arcs,
                       true,
                       grad,
                       stream_sta,
                       stream_sta_LSE,
                       gtdb.pin_names);
}

}  // namespace gt