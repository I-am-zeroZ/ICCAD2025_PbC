
#include "gputiming.h"
#include "utils.cuh"

namespace gt {
#define LSE_GAMMA 0.2f

__device__ bool equal(float a, float b) {
    return fabs(a - b) < 1e-6;
}

__device__ void propagateSlew(index_type arc_id,
                              index_type from_pin_id,
                              index_type to_pin_id,
                              float *pinSlew,
                              float *pinLoad,
                              float *pinImpulse,
                              float *pinRootDelay,
                              float *arcDelay,
                              int arc_type,
                              int *timing_arc_id_map,
                              GPULutAllocator *d_allocator) {
    const int idx = blockIdx.x * blockDim.x + threadIdx.x;
    const int i = idx & 0b111;
    if ((arc_type == 0) && (i < NUM_ATTR)) {
        float si = pinSlew[from_pin_id * NUM_ATTR + i];
        if (isnan(si)) return;
        float imp = pinImpulse[to_pin_id * NUM_ATTR + i];
        float so = si < 0.0 ? -sqrt(si * si + imp * imp) : sqrt(si * si + imp * imp);
        pinSlew[to_pin_id * NUM_ATTR + i] = so;
    } else if (arc_type == 1) {
        int el = i >> 2;
        int fel_rf = i >> 1;
        int tel_rf = ((i & 0b100) >> 1) + (i & 1);
        int irf = fel_rf & 1;
        int orf = tel_rf & 1;
        if ((timing_arc_id_map[arc_id * 2 + el] == -1) || isnan(pinSlew[from_pin_id * NUM_ATTR + fel_rf])) return;
        float si = pinSlew[from_pin_id * NUM_ATTR + fel_rf];
        float lc = pinLoad[to_pin_id * NUM_ATTR + tel_rf];
        int timing_id = timing_arc_id_map[arc_id * 2 + el];
        float so = d_allocator->query(timing_id, irf, orf, si, lc, 1);
        if (isnan(so)) return;
        if (isnan(pinSlew[to_pin_id * NUM_ATTR + tel_rf]) || ((pinSlew[to_pin_id * NUM_ATTR + tel_rf] > so) ^ el)) {
            atomicExch(&pinSlew[to_pin_id * NUM_ATTR + tel_rf], so);
        }
    }
}

__device__ void propagateDelay(index_type arc_id,
                               index_type from_pin_id,
                               index_type to_pin_id,
                               float *pinSlew,
                               float *pinLoad,
                               float *pinImpulse,
                               float *pinRootDelay,
                               float *arcDelay,
                               int arc_type,
                               int *timing_arc_id_map,
                               GPULutAllocator *d_allocator) {
    const int idx = blockIdx.x * blockDim.x + threadIdx.x;
    const int i = idx & 0b111;
    if ((arc_type == 0) && (i < NUM_ATTR)) {
        float delay = pinRootDelay[to_pin_id * NUM_ATTR + i];
        int el_rf_rf = (i << 1) + (i & 1);
        arcDelay[arc_id * 2 * NUM_ATTR + el_rf_rf] = delay;
    } else if (arc_type == 1) {
        int el = i >> 2;
        int fel_rf = i >> 1;
        int tel_rf = ((i & 0b100) >> 1) + (i & 1);
        int irf = fel_rf & 1;
        int orf = tel_rf & 1;
        if ((timing_arc_id_map[arc_id * 2 + el] == -1) || isnan(pinSlew[from_pin_id * NUM_ATTR + fel_rf])) return;
        float si = pinSlew[from_pin_id * NUM_ATTR + fel_rf];
        float lc = pinLoad[to_pin_id * NUM_ATTR + tel_rf];
        int timing_id = timing_arc_id_map[arc_id * 2 + el];
        float delay = d_allocator->query(timing_id, irf, orf, si, lc, 0);
        if (isnan(delay)) return;
        arcDelay[arc_id * 2 * NUM_ATTR + i] = delay;
    }
}

__device__ void propagateAT(index_type arc_id,
                            index_type from_pin_id,
                            index_type to_pin_id,
                            float *pinAt,
                            float *arcDelay,
                            index_type *at_prefix_pin,
                            index_type *at_prefix_arc,
                            index_type *at_prefix_attr) {
    const int idx = blockIdx.x * blockDim.x + threadIdx.x;
    const int i = idx & 0b111;
    int el = i >> 2;
    int fel_rf = i >> 1;
    int tel_rf = ((i & 0b100) >> 1) + (i & 1);
    int irf = fel_rf & 1;
    int orf = tel_rf & 1;
    if (isnan(pinAt[from_pin_id * NUM_ATTR + fel_rf]) || isnan(arcDelay[arc_id * 2 * NUM_ATTR + i])) return;
    float delay = arcDelay[arc_id * 2 * NUM_ATTR + i];
    float at = pinAt[from_pin_id * NUM_ATTR + fel_rf] + delay;

    // FIXME: conflict
    if (isnan(pinAt[to_pin_id * NUM_ATTR + tel_rf]) || ((pinAt[to_pin_id * NUM_ATTR + tel_rf] > at) ^ el)) {
        atomicExch(&pinAt[to_pin_id * NUM_ATTR + tel_rf], at);
        at_prefix_pin[to_pin_id * NUM_ATTR + tel_rf] = from_pin_id;
        at_prefix_arc[to_pin_id * NUM_ATTR + tel_rf] = arc_id;
        at_prefix_attr[to_pin_id * NUM_ATTR + tel_rf] = fel_rf;
    }
}

__device__ void propagateTest(index_type arc_id,
                              index_type test_id,
                              index_type from_pin_id,
                              index_type to_pin_id,
                              int *timing_arc_id_map,
                              float *pinSlew,
                              float *pinAt,
                              float *pinRat,
                              float *testRelatedAT,
                              float *testRAT,
                              float *testConstraint,
                              float clock_period,
                              GPULutAllocator *d_allocator) {
    const int idx = blockIdx.x * blockDim.x + threadIdx.x;
    const int i = idx & 0b111;
    if (i < NUM_ATTR) {
        const int el = i >> 1;
        const int rf = i & 1;
        const int el_rf_rf = (i << 1) + (i & 1);
        if ((timing_arc_id_map[arc_id * 2 + el] == -1) || (isnan(pinSlew[to_pin_id * NUM_ATTR + i]))) return;
        int fel = el ^ 1;
        int timing_id = timing_arc_id_map[arc_id * 2 + el];
        int frf = d_allocator->d_is_rising_edge_triggered[timing_id] ? 0 : 1;
        if (frf && !d_allocator->d_is_falling_edge_triggered[timing_id]) {
            return;
        }
        const int fel_rf = (fel << 1) + frf;
        if (isnan(pinAt[from_pin_id * NUM_ATTR + fel_rf]) || isnan(pinSlew[from_pin_id * NUM_ATTR + fel_rf])) return;

        if (el == 0) {
            testRelatedAT[test_id * NUM_ATTR + i] = pinAt[from_pin_id * NUM_ATTR + fel_rf];
        } else {
            testRelatedAT[test_id * NUM_ATTR + i] = pinAt[from_pin_id * NUM_ATTR + fel_rf] + clock_period;
        }

        float sr = pinSlew[from_pin_id * NUM_ATTR + fel_rf];
        float sc = pinSlew[to_pin_id * NUM_ATTR + i];
        testConstraint[test_id * NUM_ATTR + i] = d_allocator->query(timing_id, frf, rf, sr, sc, 2);

        if (!isnan(testConstraint[test_id * NUM_ATTR + i]) && !isnan(testRelatedAT[test_id * NUM_ATTR + i])) {
            if (el == 0) {
                pinRat[to_pin_id * NUM_ATTR + i] = testRelatedAT[test_id * NUM_ATTR + i] + testConstraint[test_id * NUM_ATTR + i];
            } else {
                pinRat[to_pin_id * NUM_ATTR + i] = testRelatedAT[test_id * NUM_ATTR + i] - testConstraint[test_id * NUM_ATTR + i];
            }
            testRAT[test_id * NUM_ATTR + i] = pinRat[to_pin_id * NUM_ATTR + i];
        }
    }
}

__global__ void propagatePin(index_type *level_list,
                             index_type *pin_backward_arc_list_end,
                             index_type *pin_backward_arc_list,
                             index_type *timing_arc_from_pin_id,
                             int *arc_types,
                             int *arc_id2test_id,
                             float *pinSlew,
                             float *pinLoad,
                             float *pinImpulse,
                             float *pinRootDelay,
                             float *pinAt,
                             float *pinRat,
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
                             index_type level_start_offset,
                             int num_pins_level,
                             float clock_period,
                             GPULutAllocator *d_allocator) {
    const int idx = blockIdx.x * blockDim.x + threadIdx.x;
    const int pin_idx = idx >> 3;
    // __shared__ float pinAT_LSE_tmp[512];
    if (pin_idx < num_pins_level) {
        index_type to_pin_id = level_list[level_start_offset + pin_idx];
        for (index_type i = pin_backward_arc_list_end[to_pin_id]; i < pin_backward_arc_list_end[to_pin_id + 1]; i++) {
            index_type arc_id = pin_backward_arc_list[i];
            index_type from_pin_id = timing_arc_from_pin_id[arc_id];
            int arc_type = arc_types[arc_id];
            propagateSlew(arc_id, from_pin_id, to_pin_id, pinSlew, pinLoad, pinImpulse, pinRootDelay, arcDelay, arc_type, timing_arc_id_map, d_allocator);
            propagateDelay(arc_id, from_pin_id, to_pin_id, pinSlew, pinLoad, pinImpulse, pinRootDelay, arcDelay, arc_type, timing_arc_id_map, d_allocator);
            propagateAT(arc_id, from_pin_id, to_pin_id, pinAt, arcDelay, at_prefix_pin, at_prefix_arc, at_prefix_attr);
            int test_id = arc_id2test_id[arc_id];
            if (clock_period > 0 && test_id != -1) {
                propagateTest(arc_id, test_id, from_pin_id, to_pin_id, timing_arc_id_map, pinSlew, pinAt, pinRat, testRelatedAT, testRAT, testConstraint, clock_period, d_allocator);
            }
        }
        const int idx2 = threadIdx.x & 0b111;
        if (idx2 < 2) {
            float pinAT_mx = max(pinAt[to_pin_id * NUM_ATTR + idx2 + 2], pinAt[to_pin_id * NUM_ATTR + idx2 + 3]) * 2;
            float local_pinAT_LSE = 0;
            // calculate pinAT_mx
            for (index_type i = pin_backward_arc_list_end[to_pin_id]; i < pin_backward_arc_list_end[to_pin_id + 1]; i++) {
                index_type arc_id = pin_backward_arc_list[i];
                index_type from_pin_id = timing_arc_from_pin_id[arc_id];
                int arc_type = arc_types[arc_id];
                for (int j = 0; j < arc_type + 1; j++) {
                    float arc_delay;
                    if (arc_type == 0) {
                        // delay = arcDelay[arc_id * 2 * NUM_ATTR + (threadIdx.x + j*2) + NUM_ATTR]; // Use late timings
                        arc_delay = pinRootDelay[arc_id * NUM_ATTR + idx2 + 2];
                    }else {
                        arc_delay = arcDelay[arc_id * 2 * NUM_ATTR + (idx2 + j*2) + NUM_ATTR]; // Use late timings
                    }
                    if (isnan(arc_delay)) {
                        arc_delay = 0.0f;
                    }
                    float pin_delay = pinAT_LSE[from_pin_id * 2 + (idx2^j)];
                    if (equal(pin_delay, 0.0f) || isnan(pin_delay)) {
                        pin_delay = pinAt[to_pin_id * NUM_ATTR + idx2 + 2];
                    }
                    float at = pin_delay + arc_delay;
                    pinAT_mx = max(pinAT_mx, at);
                }
            }
            // calculate local_pinAT_LSE
            for (index_type i = pin_backward_arc_list_end[to_pin_id]; i < pin_backward_arc_list_end[to_pin_id + 1]; i++) {
                index_type arc_id = pin_backward_arc_list[i];
                index_type from_pin_id = timing_arc_from_pin_id[arc_id];
                int arc_type = arc_types[arc_id];
                for (int j = 0; j < arc_type + 1; j++) {
                    float arc_delay;
                    if (arc_type == 0) {
                        // delay = arcDelay[arc_id * 2 * NUM_ATTR + (threadIdx.x + j*2) + NUM_ATTR]; // Use late timings
                        arc_delay = pinRootDelay[arc_id * NUM_ATTR + idx2 + 2];
                    }else {
                        arc_delay = arcDelay[arc_id * 2 * NUM_ATTR + (idx2 + j*2) + NUM_ATTR]; // Use late timings
                    }
                    if (isnan(arc_delay)) {
                        arc_delay = 0.0f;
                    }
                    float pin_delay = pinAT_LSE[from_pin_id * 2 + (idx2^j)];
                    if (equal(pin_delay, 0.0f) || isnan(pin_delay)) {
                        pin_delay = pinAt[to_pin_id * NUM_ATTR + idx2 + 2];
                    }
                    float at = pin_delay + arc_delay;
                    // printf("from_pin_id = %d, to_pin_id = %d, arc_type = %d, at = %f, pinAT_mx = %f, arc_delay = %f, pin_delay = %f, exp(...) = %f\n", from_pin_id, to_pin_id, arc_type, at, pinAT_mx, arc_delay, pin_delay, exp((at - pinAT_mx) / LSE_GAMMA));

                    local_pinAT_LSE += exp((at - pinAT_mx) / LSE_GAMMA);
                }
            }
            for (index_type i = pin_backward_arc_list_end[to_pin_id]; i < pin_backward_arc_list_end[to_pin_id + 1]; i++) {
                index_type arc_id = pin_backward_arc_list[i];
                index_type from_pin_id = timing_arc_from_pin_id[arc_id];
                int arc_type = arc_types[arc_id];
                for (int j = 0; j < arc_type + 1; j++) {
                    float arc_delay;
                    if (arc_type == 0) {
                        // delay = arcDelay[arc_id * 2 * NUM_ATTR + (threadIdx.x + j*2) + NUM_ATTR]; // Use late timings
                        arc_delay = pinRootDelay[arc_id * NUM_ATTR + idx2 + 2];
                    }else {
                        arc_delay = arcDelay[arc_id * 2 * NUM_ATTR + (idx2 + j*2) + NUM_ATTR]; // Use late timings
                    }
                    if (isnan(arc_delay)) {
                        arc_delay = 0.0f;
                    }
                    float pin_delay = pinAT_LSE[from_pin_id * 2 + (idx2^j)];
                    if (equal(pin_delay, 0.0f) || isnan(pin_delay)) {
                        pin_delay = pinAt[to_pin_id * NUM_ATTR + idx2 + 2];
                    }
                    float at = pin_delay + arc_delay;
                    // printf("from_pin_id = %d, to_pin_id = %d, arc_type = %d, at = %f, pinAT_mx = %f, arc_delay = %f, pin_delay = %f, exp(...) = %f\n", from_pin_id, to_pin_id, arc_type, at, pinAT_mx, arc_delay, pin_delay, exp((at - pinAT_mx) / LSE_GAMMA));

                    local_pinAT_LSE += exp((at - pinAT_mx) / LSE_GAMMA);
                }
            }
            local_pinAT_LSE = max(1.0f, local_pinAT_LSE);
            for (index_type i = pin_backward_arc_list_end[to_pin_id]; i < pin_backward_arc_list_end[to_pin_id + 1]; i++) {
                index_type arc_id = pin_backward_arc_list[i];
                index_type from_pin_id = timing_arc_from_pin_id[arc_id];
                int arc_type = arc_types[arc_id];
                for (int j = 0; j < arc_type + 1; j++) {
                    float arc_delay;
                    if (arc_type == 0) {
                        // delay = arcDelay[arc_id * 2 * NUM_ATTR + (threadIdx.x + j*2) + NUM_ATTR]; // Use late timings
                        arc_delay = pinRootDelay[arc_id * NUM_ATTR + idx2 + 2];
                        if (isnan(arc_delay)) {
                            arc_delay = 0.0f;
                        }
                    }else {
                        arc_delay = arcDelay[arc_id * 2 * NUM_ATTR + (idx2 + j*2) + NUM_ATTR]; // Use late timings
                    }
                    float pin_delay = pinAT_LSE[from_pin_id * 2 + (idx2^j)];
                    if (equal(pin_delay, 0.0f) || isnan(pin_delay)) {
                        pin_delay = pinAt[to_pin_id * NUM_ATTR + idx2 + 2];
                    }
                    float at = pin_delay + arc_delay;
                    float weight = (exp((at - pinAT_mx) / LSE_GAMMA) / local_pinAT_LSE) / 2; // divided by 2 due to two transitions
                    if (arc_type == 1) { // type 1 is cell delay
                        weight *= (pin_delay / (arc_delay + pin_delay));
                    }
                    if (weight > 0.0f) {
                        pinAT_LSE_weight[arc_id * 2 + (idx2^j)] += weight;
                    }
                    // printf("from %d -> to %d, pinAT_LSE_weight[%d][%d] = %f\n", from_pin_id, to_pin_id, arc_id, idx2^j, pinAT_LSE_weight[arc_id * 2 + (idx2^j)]);
                }
            }
            local_pinAT_LSE = max(1.0f, pinAT_mx + LSE_GAMMA * log(local_pinAT_LSE));
            pinAT_LSE[to_pin_id * 2 + idx2] = local_pinAT_LSE;
            // printf("pinAT_LSE[%d][%d] = %f\n", to_pin_id, idx2, local_pinAT_LSE);
            // printf("pinAt[%d][%d] = %f\n", to_pin_id, idx2, pinAt[to_pin_id * NUM_ATTR + idx2 + 2]);
        }
    }
}

__device__ void propagateRAT(index_type arc_id,
                             int arc_type,
                             index_type from_pin_id,
                             index_type to_pin_id,
                             float *pinAt,
                             float *pinRat,
                             float *arcDelay,
                             int *timing_arc_id_map,
                             float *from_rats,
                             GPULutAllocator *d_allocator) {
    const int idx = blockIdx.x * blockDim.x + threadIdx.x;
    const int i = idx & 0b111;
    if ((arc_type == 0) && (i < NUM_ATTR)) {
        const int el_rf_rf = (i << 1) + (i & 1);
        const int el = i >> 1;
        if (isnan(pinRat[to_pin_id * NUM_ATTR + i]) || isnan(arcDelay[arc_id * 2 * NUM_ATTR + el_rf_rf])) return;
        float delay = arcDelay[arc_id * 2 * NUM_ATTR + el_rf_rf];
        float rat = pinRat[to_pin_id * NUM_ATTR + i] - delay;
        if (isnan(pinRat[from_pin_id * NUM_ATTR + i]) || ((pinRat[from_pin_id * NUM_ATTR + i] < rat) ^ el)) {
            atomicExch(&pinRat[from_pin_id * NUM_ATTR + i], rat);
        }
    } else if (arc_type == 1) {
        int el = i >> 2;
        int fel_rf = i >> 1;
        int tel_rf = ((i & 0b100) >> 1) + (i & 1);
        int irf = fel_rf & 1;
        int orf = tel_rf & 1;
        if (timing_arc_id_map[arc_id * 2 + el] == -1) return;
        int timing_id = timing_arc_id_map[arc_id * 2 + el];
        if (!d_allocator->d_is_constraint[timing_id]) {
            if (isnan(pinRat[to_pin_id * NUM_ATTR + tel_rf]) || isnan(arcDelay[arc_id * 2 * NUM_ATTR + i])) return;
            float delay = arcDelay[arc_id * 2 * NUM_ATTR + i];
            float rat = pinRat[to_pin_id * NUM_ATTR + tel_rf] - delay;
            from_rats[threadIdx.x] = rat;
        } else {
            if (!d_allocator->is_transition_defined(timing_id, irf, orf)) return;
            if (el == 0) {
                const int fel_rf = 2 + irf;
                const int tel_rf = orf;
                float at = pinAt[from_pin_id * NUM_ATTR + fel_rf];
                if (isnan(pinRat[to_pin_id * NUM_ATTR + tel_rf]) || isnan(pinAt[to_pin_id * NUM_ATTR + tel_rf]) || isnan(at)) return;
                float slack = (pinRat[to_pin_id * NUM_ATTR + tel_rf] - pinAt[to_pin_id * NUM_ATTR + tel_rf]) * -1;
                float rat = at + slack;
                from_rats[threadIdx.x] = rat;
            } else {
                const int fel_rf = irf;
                const int tel_rf = 2 + orf;
                float at = pinAt[from_pin_id * NUM_ATTR + fel_rf];
                if (isnan(pinRat[to_pin_id * NUM_ATTR + tel_rf]) || isnan(pinAt[to_pin_id * NUM_ATTR + tel_rf]) || isnan(at)) return;
                float slack = (pinRat[to_pin_id * NUM_ATTR + tel_rf] - pinAt[to_pin_id * NUM_ATTR + tel_rf]);
                float rat = at - slack;
                from_rats[threadIdx.x] = rat;
            }
        }
    }
}

__global__ void propagatePinBack(index_type *level_list,
                                 index_type *pin_forward_arc_list_end,
                                 index_type *pin_forward_arc_list,
                                 index_type *timing_arc_to_pin_id,
                                 int *arc_types,
                                 int *arc_id2test_id,
                                 float *pinSlew,
                                 float *pinLoad,
                                 float *pinImpulse,
                                 float *pinRootDelay,
                                 float *pinAt,
                                 float *pinRat,
                                 float *testRelatedAT,
                                 float *testConstraint,
                                 float *arcDelay,
                                 float *pinAT_LSE,
                                 float *pinAT_LSE_weight,
                                 float *pinSlack_grad,
                                 bool last_level,
                                 int *timing_arc_id_map,
                                 index_type level_start_offset,
                                 int num_pins_level,
                                 float clock_period,
                                 GPULutAllocator *d_allocator) {
    const int idx = blockIdx.x * blockDim.x + threadIdx.x;
    const int pin_idx = idx >> 3;
    extern __shared__ float from_rats[];

    if (pin_idx < num_pins_level) {
        index_type from_pin_id = level_list[level_start_offset + pin_idx];
        for (index_type i = pin_forward_arc_list_end[from_pin_id]; i < pin_forward_arc_list_end[from_pin_id + 1]; i++) {
            index_type arc_id = pin_forward_arc_list[i];
            index_type to_pin_id = timing_arc_to_pin_id[arc_id];
            int arc_type = arc_types[arc_id];
            if ((threadIdx.x % (2 * NUM_ATTR)) == 0) {
                for (int i = threadIdx.x; i < threadIdx.x + 2 * NUM_ATTR; i++) from_rats[i] = nanf("");
            }
            __syncthreads();

            propagateRAT(arc_id, arc_type, from_pin_id, to_pin_id, pinAt, pinRat, arcDelay, timing_arc_id_map, from_rats, d_allocator);

            __syncthreads();
            if ((threadIdx.x % (2 * NUM_ATTR)) == 0) {
                for (int ti = threadIdx.x; ti < threadIdx.x + 2 * NUM_ATTR; ti++) {
                    const int i = ti & 0b111;
                    if (isnan(from_rats[ti])) continue;
                    int el = i >> 2;
                    int fel_rf = i >> 1;
                    int tel_rf = ((i & 0b100) >> 1) + (i & 1);
                    int irf = fel_rf & 1;
                    int orf = tel_rf & 1;
                    int timing_id = timing_arc_id_map[arc_id * 2 + el];
                    float rat = from_rats[ti];
                    if (!d_allocator->d_is_constraint[timing_id]) {
                        if (isnan(pinRat[from_pin_id * NUM_ATTR + fel_rf]) || ((pinRat[from_pin_id * NUM_ATTR + fel_rf] < rat) ^ el)) {
                            atomicExch(&pinRat[from_pin_id * NUM_ATTR + fel_rf], rat);
                        }
                    } else {
                        if (el == 0) {
                            const int fel_rf = 2 + irf;
                            const int tel_rf = orf;
                            if (isnan(pinRat[from_pin_id * NUM_ATTR + fel_rf]) || (pinRat[from_pin_id * NUM_ATTR + fel_rf] > rat)) {
                                atomicExch(&pinRat[from_pin_id * NUM_ATTR + fel_rf], rat);
                            }
                        } else {
                            const int fel_rf = irf;
                            const int tel_rf = 2 + orf;
                            if (isnan(pinRat[from_pin_id * NUM_ATTR + fel_rf]) || (pinRat[from_pin_id * NUM_ATTR + fel_rf] < rat)) {
                                atomicExch(&pinRat[from_pin_id * NUM_ATTR + fel_rf], rat);
                            }
                        }
                    }
                }
            }
        }
        const int idx2 = threadIdx.x & 0b111;
        if (idx2 < 2) {
            
            for (index_type i = pin_forward_arc_list_end[from_pin_id]; i < pin_forward_arc_list_end[from_pin_id + 1]; i++) {
                index_type arc_id = pin_forward_arc_list[i];
                index_type to_pin_id = timing_arc_to_pin_id[arc_id];
                int arc_type = arc_types[arc_id];
                if (equal(pinSlack_grad[to_pin_id * 2 + idx2], 0.0f)) {
                    pinSlack_grad[to_pin_id * 2 + idx2] = min((pinRat[to_pin_id * NUM_ATTR + idx2 + 2] - pinAT_LSE[to_pin_id * 2 + idx2]), 0.0f);
                }
                for (int j = 0; j < 2; j++) {
                    if (pinAT_LSE_weight[arc_id * 2 + j] > 0.0f) {
                        atomicAdd(&pinSlack_grad[from_pin_id * 2 + j], pinSlack_grad[to_pin_id * 2 + idx2] * pinAT_LSE_weight[arc_id * 2 + j]);
                        // printf("from [%d][%d] (slack_grad %f) -> [%d][%d] (slack_grad %f) LSE_weight %f\n", to_pin_id, j, pinSlack_grad[to_pin_id * 2 + j], from_pin_id, idx2, pinSlack_grad[from_pin_id * 2 + j], pinAT_LSE_weight[arc_id * 2 + j]);
                    }
                }
            }
        }
    }
}

__global__ void set_zero_pinSlack_grad(float *pinSlack_grad, int num_pins) {
    const int idx1 = blockIdx.x * blockDim.x + threadIdx.x;
    const int idx2 = idx1 + num_pins;
    if (idx1 < num_pins) {
        pinSlack_grad[idx1] = 0.0f;
        pinSlack_grad[idx2] = 0.0f;
    }
}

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
                        float *pinAt,
                        float *pinRat,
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
                        bool deterministic) {
    for (int i = 1; i < level_list_end_cpu.size() - 1; i++) {
        int num_pins_level = level_list_end_cpu[i + 1] - level_list_end_cpu[i];
        index_type level_start_offset = level_list_end_cpu[i];
        // printf("==== level %d ======= %d \n", i, num_pins_level);
        propagatePin<<<BLOCK_NUMBER(num_pins_level * 2 * NUM_ATTR), BLOCK_SIZE>>>(level_list,
                                                                                  pin_backward_arc_list_end,
                                                                                  pin_backward_arc_list,
                                                                                  timing_arc_from_pin_id,
                                                                                  arc_types,
                                                                                  arc_id2test_id,
                                                                                  pinSlew,
                                                                                  pinLoad,
                                                                                  pinImpulse,
                                                                                  pinRootDelay,
                                                                                  pinAt,
                                                                                  pinRat,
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
                                                                                  level_start_offset,
                                                                                  num_pins_level,
                                                                                  clock_period,
                                                                                  d_allocator);

        cudaDeviceSynchronize();
    }
    cudaDeviceSynchronize();
    cudaMemset(pinSlack_grad, 0, num_pins * 2 * sizeof(float));
    // set zero for pinSlack_grad
    // set_zero_pinSlack_grad<<<512, (num_pins+512-1)/512>>>(pinSlack_grad, num_pins);
    for (int i = level_list_end_cpu.size() - 3; i >= 0; i--) {
        int num_pins_level = level_list_end_cpu[i + 1] - level_list_end_cpu[i];
        index_type level_start_offset = level_list_end_cpu[i];
        // printf("==== level %d ======= %d \n", i, num_pins_level);
        propagatePinBack<<<BLOCK_NUMBER(num_pins_level * 2 * NUM_ATTR), BLOCK_SIZE, BLOCK_SIZE * sizeof(float)>>>(level_list,
                                                                                                                  pin_forward_arc_list_end,
                                                                                                                  pin_forward_arc_list,
                                                                                                                  timing_arc_to_pin_id,
                                                                                                                  arc_types,
                                                                                                                  arc_id2test_id,
                                                                                                                  pinSlew,
                                                                                                                  pinLoad,
                                                                                                                  pinImpulse,
                                                                                                                  pinRootDelay,
                                                                                                                  pinAt,
                                                                                                                  pinRat,
                                                                                                                  testRelatedAT,
                                                                                                                  testConstraint,
                                                                                                                  arcDelay,
                                                                                                                  pinAT_LSE,
                                                                                                                  pinAT_LSE_weight,
                                                                                                                  pinSlack_grad,
                                                                                                                  i == level_list_end_cpu.size() - 3,
                                                                                                                  timing_arc_id_map,
                                                                                                                  level_start_offset,
                                                                                                                  num_pins_level,
                                                                                                                  clock_period,
                                                                                                                  d_allocator);

        cudaDeviceSynchronize();
    }
    cudaDeviceSynchronize();

    // dump pinAT, pinAT_LSE, pinRat-pinAT, pinSlack_grad
    float *pinAT_cpu = new float[num_pins * NUM_ATTR * 2];
    float *pinAT_LSE_cpu = new float[num_pins * 2];
    float *pinRat_cpu = new float[num_pins * NUM_ATTR * 2];
    float *pinSlack_grad_cpu = new float[num_pins * 2];
    cudaMemcpy(pinAT_cpu, pinAt, num_pins * NUM_ATTR * 2 * sizeof(float), cudaMemcpyDeviceToHost);
    cudaMemcpy(pinAT_LSE_cpu, pinAT_LSE, num_pins * 2 * sizeof(float), cudaMemcpyDeviceToHost);
    cudaMemcpy(pinRat_cpu, pinRat, num_pins * NUM_ATTR * sizeof(float), cudaMemcpyDeviceToHost);
    cudaMemcpy(pinSlack_grad_cpu, pinSlack_grad, num_pins * 2 * sizeof(float), cudaMemcpyDeviceToHost);
    for (int i = 0; i < num_pins; i++) {
        std::cout << "Pin: " << i << std::endl;
        std::cout << "pinAT: " << pinAT_cpu[i * NUM_ATTR * 2 + NUM_ATTR] << " " << pinAT_cpu[i * NUM_ATTR * 2 + NUM_ATTR + 1] << std::endl;
        std::cout << "pinAT_LSE: " << pinAT_LSE_cpu[i*2] << " " << pinAT_LSE_cpu[i*2 + 1] << std::endl;
        std::cout << "pinRat-pinAT: " << pinRat_cpu[i * NUM_ATTR * 2 + NUM_ATTR] - pinAT_cpu[i * NUM_ATTR * 2 + NUM_ATTR] << " " << pinRat_cpu[i * NUM_ATTR * 2 + NUM_ATTR + 1] - pinAT_cpu[i * NUM_ATTR * 2 + NUM_ATTR + 1] << std::endl;
        std::cout << "pinSlack_grad: " << pinSlack_grad_cpu[i*2] << " " << pinSlack_grad_cpu[i*2 + 1] << std::endl;
        std::cout << "--------------------------------" << std::endl;
    }
    delete[] pinAT_cpu;
    delete[] pinAT_LSE_cpu;
    delete[] pinRat_cpu;
    delete[] pinSlack_grad_cpu;
}

}  // namespace gt
