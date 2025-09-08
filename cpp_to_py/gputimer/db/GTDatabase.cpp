

#include "GTDatabase.h"

#include "common/common.h"
#include "common/db/Cell.h"
#include "common/db/Database.h"
#include "common/db/Pin.h"
#include "common/lib/Liberty.h"
#include "common/lib/Timing.h"
#include "common/lib/sdc/sdc.h"
#include "io_parser/gp/GPDatabase.h"

namespace gt {

bool GTDatabase::is_redundant_timing(const TimingArc* timing_arc, Split el) {
    if (timing_arc->from_port_->name == timing_arc->to_port_->name) return true;
    if (timing_arc->related_port_name_.empty()) return true;
    if (timing_arc->timing_type_ == TimingType::non_seq_setup_rising || timing_arc->timing_type_ == TimingType::non_seq_setup_falling || timing_arc->timing_type_ == TimingType::non_seq_hold_rising ||
        timing_arc->timing_type_ == TimingType::non_seq_hold_falling)
        return true;
    switch (el) {
        case MIN:
            if (timing_arc->is_max_constraint()) {
                return true;
            }
            break;
        case MAX:
            if (timing_arc->is_min_constraint()) {
                return true;
            }
            break;
    }
    return false;
}

GTDatabase::GTDatabase(shared_ptr<db::Database> rawdb_, shared_ptr<gp::GPDatabase> gpdb_, shared_ptr<TimingTorchRawDB> timing_raw_db_) : rawdb(*rawdb_), gpdb(*gpdb_), timing_raw_db(*timing_raw_db_) {
    cell_libs_[MIN] = rawdb.cell_libs_[MIN];
    cell_libs_[MAX] = rawdb.cell_libs_[MAX];
}


void GTDatabase::ExtractTimingGraph() {
    res_unit = cell_libs_[MIN]->resistance_unit_->value();
    cap_unit = cell_libs_[MIN]->capacitance_unit_->value();
    time_unit = cell_libs_[MIN]->time_unit_->value();
    pin_names = gpdb.getPinNames();
    net_names = gpdb.getNetNames();
    
    //  Flatten Liberty Cell Timing
    for (db::CellType* cell_type : rawdb.celltypes) {
        string cell_type_name = cell_type->name;
        array<LibertyCell*, 2> liberty_cell_view = {cell_libs_[MIN]->get_cell(cell_type_name), cell_libs_[MAX]->get_cell(cell_type_name)};
        if (!liberty_cell_view[MIN] || !liberty_cell_view[MAX]) {
            liberty_cell_type2port_list_end.push_back(liberty_cell_type2port_list_end.back());
            continue;
        }
        liberty_cell_type2port_list_end.push_back(liberty_cell_type2port_list_end.back() + liberty_cell_view[MIN]->ports_.size());
        for (int i = 0; i < liberty_cell_view[MIN]->ports_.size(); i++) {
            array<LibertyPort*, 2> liberty_port_view = {liberty_cell_view[MIN]->ports_[i], liberty_cell_view[MAX]->ports_[i]};
            for_each_el(el) {
                liberty_port_capacitance.push_back(liberty_port_view[el]->port_capacitance_[0].value_or(nanf("")));
                liberty_port_capacitance.push_back(liberty_port_view[el]->port_capacitance_[1].value_or(nanf("")));
                liberty_port_capacitance.push_back(liberty_port_view[el]->port_capacitance_[2].value_or(0.0f));
            }

            for_each_el(el) {
                liberty_port2timing_list_end.push_back(liberty_port2timing_list_end.back() + liberty_port_view[el]->timing_arcs_non_cond_non_bundle_.size());
                for (int j = 0; j < liberty_port_view[el]->timing_arcs_non_cond_non_bundle_.size(); j++) {
                    liberty_timing_arcs.push_back(liberty_port_view[el]->timing_arcs_non_cond_non_bundle_[j]);
                }
            }
        }
    }

    //  Traverse Circuit Pins
    //
    num_pins = gpdb.getPins().size();
    pin_names = gpdb.getPinNames();
    net_names = gpdb.getNetNames();
    pin_id2cell_type_id.resize(num_pins);
    pin_id2port_offset_id.resize(num_pins);
    STA_pins.resize(num_pins, nullptr);
    pin_capacitance.resize(2 * 3 * num_pins, 0.0f);
    for (auto& gppin : gpdb.getPins()) {
        int pin_id = gppin.getId();
        string pin_name = gppin.getName();
        string pin_macro_name = gppin.getMacroName();
        STA_pins[pin_id] = new STAPin();
        auto [ori_node_id, ori_node_pin_id, ori_net_id] = gppin.getOriDBInfo();
        if (ori_node_pin_id == -1) {
            auto dbiopin = rawdb.iopins[ori_node_id];
            pin_id2cell_type_id[pin_id] = -1;
            if (dbiopin->type->direction() == 'i') {
                primary_outputs.push_back(pin_id);
                endpoints_id.push_back(pin_id);
                primary_output2pin_id[pin_name] = pin_id;
            } else if (dbiopin->type->direction() == 'o') {
                primary_inputs.push_back(pin_id);
                primary_input2pin_id[pin_name] = pin_id;
            }
        } else {
            auto& dbcell = rawdb.cells[ori_node_id];
            LibertyCell* liberty_cell = dbcell->ctype()->liberty_cell;
            pin_id2cell_type_id[pin_id] = dbcell->ctype()->libcell();
            pin_id2port_offset_id[pin_id] = liberty_cell->ports_map_[pin_macro_name];

            int liberty_port_id = liberty_cell_type2port_list_end[pin_id2cell_type_id[pin_id]] + pin_id2port_offset_id[pin_id];

            for_each_el(el) {
                pin_capacitance[6 * pin_id + el * 2 + 0] = liberty_port_capacitance[6 * liberty_port_id + el * 3 + 0];
                pin_capacitance[6 * pin_id + el * 2 + 1] = liberty_port_capacitance[6 * liberty_port_id + el * 3 + 1];
                pin_capacitance[6 * pin_id + 4 + el] = liberty_port_capacitance[6 * liberty_port_id + el * 3 + 2];
            }
        }
        // print pid to pin name
        // printf("pin %d: %s\n", pin_id, pin_name.c_str());
    }
    num_POs = primary_outputs.size();


    //  Map Pin to Liberty Timing
    //
    auto connect_from_to_pin = [&](int from_pin_id, int to_pin_id) -> pair<STAPin*, STAPin*> {
        STAPin* from_pin = STA_pins[from_pin_id];
        STAPin* to_pin = STA_pins[to_pin_id];
        from_pin->fanout_pin_ids.insert(to_pin_id);
        to_pin->fanin_pin_ids.insert(from_pin_id);
        timing_arc_from_pin_id.push_back(from_pin_id);
        timing_arc_to_pin_id.push_back(to_pin_id);
        from_pin->timing_arc_out.push_back(num_arcs);
        to_pin->timing_arc_in.push_back(num_arcs);
        return {from_pin, to_pin};
    };

    for (auto& gpnet : gpdb.getNets()) {
        int driver_pin_id = gpnet.pins()[0];
        for (index_type i = 1; i < static_cast<index_type>(gpnet.pins().size()); i++) {
            int sink_pin_id = gpnet.pins()[i];
            auto [from_pin, to_pin] = connect_from_to_pin(driver_pin_id, sink_pin_id);
            timing_arc_id_map.push_back(-1);
            timing_arc_id_map.push_back(-1);
            arc_types.push_back(0);
            arc_id2test_id.push_back(-1);
            timing_senses.push_back("net arcs");
            timing_types.push_back("net arcs");
            num_arcs++;
        }
    }

    cell_node_type_map.resize(gpdb.getNodes().size(), -1);
    for (auto& dbcell : rawdb.cells) {
        int gpdb_id = dbcell->gpdb_id;
        int libcell_id = dbcell->ctype()->libcell();
        cell_node_type_map[gpdb_id] = libcell_id;
        for_each_el(el) {
            for (int pin_id : gpdb.getNodes()[gpdb_id].pins()) {
                int pin_id2port_start = liberty_cell_type2port_list_end[libcell_id];
                int pin_id2port_offset = pin_id2port_offset_id[pin_id];
                int port_id = pin_id2port_start + pin_id2port_offset;
                int start = liberty_port2timing_list_end[2 * port_id + el];
                int end = liberty_port2timing_list_end[2 * port_id + el + 1];
                for (int i = start; i < end; i++) {
                    TimingArc* timing_arc = liberty_timing_arcs[i];
                    if (is_redundant_timing(timing_arc, el)) {
                        continue;
                    }
                    array<int, 2> timing_view = {-1, -1};
                    timing_view[el] = i;

                    int from_pin_id = gpdb.getNodes()[gpdb_id].getPinbyPortName(timing_arc->from_port_->name);;
                    int to_pin_id = gpdb.getNodes()[gpdb_id].getPinbyPortName(timing_arc->to_port_->name);
                    auto [from_pin, to_pin] = connect_from_to_pin(from_pin_id, to_pin_id);
                    timing_arc_id_map.push_back(timing_view[MIN]);
                    timing_arc_id_map.push_back(timing_view[MAX]);
                    arc_types.push_back(1);
                    timing_senses.push_back(getTimingSenseName(timing_arc->timing_sense_));
                    timing_types.push_back(getTimingTypeName(timing_arc->timing_type_));
                    num_arcs++;

                    if (timing_arc->is_constraint()) {
                        arc_id2test_id.push_back(num_tests++);
                        test_id2_arc_id.push_back(num_arcs - 1);
                        endpoints_id.push_back(to_pin_id);
                    } else {
                        arc_id2test_id.push_back(-1);
                    }
                }
            }
        }
    }

    //  Construct Connectivity Graph
    //
    for (int i = 0; i < num_pins; i++) total_num_fanouts += STA_pins[i]->fanout_pin_ids.size();

    pin_fanout_list_end.resize(num_pins + 1);
    pin_fanout_list_end[0] = 0;
    pin_num_fanin.resize(num_pins);
    pin_fanout_list.resize(total_num_fanouts);

    index_type ptr = 0;
    index_type last_idx = 0;
    for (index_type i = 0; i < static_cast<index_type>(num_pins); i++) {
        for (auto fanout_pin_id : STA_pins[i]->fanout_pin_ids) pin_fanout_list[ptr++] = fanout_pin_id;
        last_idx += STA_pins[i]->fanout_pin_ids.size();
        pin_fanout_list_end[i + 1] = last_idx;
        pin_num_fanin[i] = STA_pins[i]->fanin_pin_ids.size();
    }
    for (int i = 0; i < num_pins; i++) {
        if (pin_num_fanin[i] == 0) pin_frontiers.push_back(i);
    }

    pin_forward_arc_list_end.push_back(0);
    pin_backward_arc_list_end.push_back(0);
    for (index_type i = 0; i < static_cast<index_type>(num_pins); i++) {
        for (auto fanout_arc : STA_pins[i]->timing_arc_out) {
            pin_forward_arc_list.push_back(fanout_arc);
        }
        pin_forward_arc_list_end.push_back(pin_forward_arc_list.size());
        for (auto fanin_arc : STA_pins[i]->timing_arc_in) {
            pin_backward_arc_list.push_back(fanin_arc);
        }
        pin_backward_arc_list_end.push_back(pin_backward_arc_list.size());
    }

    // gputimer arrays
    auto device = timing_raw_db.node_size.device();
    auto options = torch::TensorOptions().dtype(torch::kInt32);
    // Timer graph topology variables
    timing_raw_db.pin_forward_arc_list = torch::from_blob(pin_forward_arc_list.data(), {static_cast<index_type>(pin_forward_arc_list.size())}, options).contiguous().to(device);
    timing_raw_db.pin_forward_arc_list_end = torch::from_blob(pin_forward_arc_list_end.data(), {static_cast<index_type>(pin_forward_arc_list_end.size())}, options).contiguous().to(device);
    timing_raw_db.pin_backward_arc_list = torch::from_blob(pin_backward_arc_list.data(), {static_cast<index_type>(pin_backward_arc_list.size())}, options).contiguous().to(device);
    timing_raw_db.pin_backward_arc_list_end = torch::from_blob(pin_backward_arc_list_end.data(), {static_cast<index_type>(pin_backward_arc_list_end.size())}, options).contiguous().to(device);
    timing_raw_db.timing_arc_from_pin_id = torch::from_blob(timing_arc_from_pin_id.data(), {static_cast<index_type>(timing_arc_from_pin_id.size())}, options).contiguous().to(device);
    timing_raw_db.timing_arc_to_pin_id = torch::from_blob(timing_arc_to_pin_id.data(), {static_cast<index_type>(timing_arc_to_pin_id.size())}, options).contiguous().to(device);
    timing_raw_db.pin_num_fanin = torch::from_blob(pin_num_fanin.data(), {static_cast<index_type>(pin_num_fanin.size())}, options).contiguous().to(device);
    timing_raw_db.pin_fanout_list = torch::from_blob(pin_fanout_list.data(), {static_cast<index_type>(pin_fanout_list.size())}, options).contiguous().to(device);
    timing_raw_db.pin_fanout_list_end = torch::from_blob(pin_fanout_list_end.data(), {static_cast<index_type>(pin_fanout_list_end.size())}, options).contiguous().to(device);

    // Timer timing liberty variables
    timing_raw_db.arc_types = torch::from_blob(arc_types.data(), {static_cast<int>(arc_types.size())}, options).contiguous().to(device);
    timing_raw_db.timing_arc_id_map = torch::from_blob(timing_arc_id_map.data(), {static_cast<int>(timing_arc_id_map.size())}, options).contiguous().to(device);
    timing_raw_db.arc_id2test_id = torch::from_blob(arc_id2test_id.data(), {static_cast<int>(arc_id2test_id.size())}, options).contiguous().to(device);
    timing_raw_db.test_id2_arc_id = torch::from_blob(test_id2_arc_id.data(), {static_cast<int>(test_id2_arc_id.size())}, options).contiguous().to(device);
    timing_raw_db.endpoints_id = torch::from_blob(endpoints_id.data(), {static_cast<index_type>(endpoints_id.size())}, options).contiguous().to(device);

    timing_raw_db.pinSlew = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    timing_raw_db.pinLoad = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    timing_raw_db.pinRAT = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    timing_raw_db.pinAT = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    timing_raw_db.pinImpulse = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    timing_raw_db.pinRootDelay = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    torch::fill_(timing_raw_db.pinSlew, nanf(""));
    torch::fill_(timing_raw_db.pinRAT, nanf(""));
    torch::fill_(timing_raw_db.pinAT, nanf(""));
    torch::fill_(timing_raw_db.pinImpulse, nanf(""));
    torch::fill_(timing_raw_db.pinRootDelay, nanf(""));

    timing_raw_db.arcDelay = torch::zeros({num_arcs, 2 * NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    timing_raw_db.pinImpulse_ref = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    timing_raw_db.pinLoad_ref = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    timing_raw_db.pinLoad_ratio = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    timing_raw_db.pinRootDelay_ref = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    timing_raw_db.pinRootDelay_ratio = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();
    timing_raw_db.pinRootDelay_compensation = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(device))).contiguous();

    logger.info("Design info: %d pins, %d arcs, %d tests", num_pins, num_arcs, num_tests);
}

void GTDatabase::readSdc(sdc::SDC& sdc) {
    for (auto& command : sdc.commands) {
        std::visit(Functors{[this](auto&& cmd) { _read_sdc(cmd); }}, command);
    }

    logger.info("readSdc done");

    // print out all elements in clk_pin_names2clock_latencies
    if (logger.is_verbose()) {
        for (const auto& [pin, latency] : clk_pin_names2clock_latencies) {
            logger.verbose("Clock pin: %s, latency: %f", pin.c_str(), latency);
        }
    }

    // string clock_name = clocks.begin()->second.source_name();
    string clock_name = gpdb.getPins()[clocks.begin()->second.source_id()].getName();
    float period = clocks.begin()->second.period();
    logger.info("clock: %s, period: %.2f", clock_name.c_str(), period);

    net_is_clock.resize(gpdb.getNets().size(), 0);
    for (auto& gpnet : gpdb.getNets()) {
        if (gpnet.getName() == clock_name) {
            net_is_clock[gpnet.getId()] = 1;
        }
    }

    // set nan slew of PIs to half period
    for (auto& pi : primary_inputs) {
        if (torch::isnan(timing_raw_db.pinSlew[pi][0]).item<bool>()) timing_raw_db.pinSlew[pi][0] = 0.0f;
        if (torch::isnan(timing_raw_db.pinSlew[pi][1]).item<bool>()) timing_raw_db.pinSlew[pi][1] = 0.0f;
        if (torch::isnan(timing_raw_db.pinSlew[pi][2]).item<bool>()) timing_raw_db.pinSlew[pi][2] = 0.0f;
        if (torch::isnan(timing_raw_db.pinSlew[pi][3]).item<bool>()) timing_raw_db.pinSlew[pi][3] = 0.0f;
        // if (torch::isnan(pinAT[pi][0]).item<bool>()) pinAT[pi][0] = 0.0f;
        // if (torch::isnan(pinAT[pi][1]).item<bool>()) pinAT[pi][1] = period / 2.0;
        // if (torch::isnan(pinAT[pi][2]).item<bool>()) pinAT[pi][2] = 0.0f;
        // if (torch::isnan(pinAT[pi][3]).item<bool>()) pinAT[pi][3] = period / 2.0;
    }

    if (clocks.begin()->second.source_id() != -1) {
        int clock_pin_id = clocks.begin()->second.source_id();
        if (torch::isnan(timing_raw_db.pinAT[clock_pin_id][0]).item<bool>()) timing_raw_db.pinAT[clock_pin_id][0] = 0.0f;
        if (torch::isnan(timing_raw_db.pinAT[clock_pin_id][1]).item<bool>()) timing_raw_db.pinAT[clock_pin_id][1] = 0.0f;
        if (torch::isnan(timing_raw_db.pinAT[clock_pin_id][2]).item<bool>()) timing_raw_db.pinAT[clock_pin_id][2] = 0.0f;
        if (torch::isnan(timing_raw_db.pinAT[clock_pin_id][3]).item<bool>()) timing_raw_db.pinAT[clock_pin_id][3] = 0.0f;
        // if (torch::isnan(timing_raw_db.pinAT[clock_pin_id][0]).item<bool>()) timing_raw_db.pinAT[clock_pin_id][0] = 0.0f;
        // if (torch::isnan(timing_raw_db.pinAT[clock_pin_id][1]).item<bool>()) timing_raw_db.pinAT[clock_pin_id][1] = period / 2.0;
        // if (torch::isnan(timing_raw_db.pinAT[clock_pin_id][2]).item<bool>()) timing_raw_db.pinAT[clock_pin_id][2] = 0.0f;
        // if (torch::isnan(timing_raw_db.pinAT[clock_pin_id][3]).item<bool>()) timing_raw_db.pinAT[clock_pin_id][3] = period / 2.0;
    }
}

// Sets input delay on pins or input ports relative to a clock signal.
void GTDatabase::_read_sdc(sdc::SetUnits& obj) {
    if (obj.time.has_value()) {
        auto s = *obj.time;
        if (s == "ps") sdc_time_unit = 1e-12;
        if (s == "ns") sdc_time_unit = 1e-9;
        if (s == "us") sdc_time_unit = 1e-6;
        if (s == "ms") sdc_time_unit = 1e-3;
        if (s == "s") sdc_time_unit = 1.0;
    }
    if (obj.capacitance.has_value()) {
        auto s = *obj.capacitance;
        if (s == "fF") sdc_cap_unit = 1e-15;
        if (s == "pF") sdc_cap_unit = 1e-12;
        if (s == "nF") sdc_cap_unit = 1e-9;
        if (s == "uF") sdc_cap_unit = 1e-6;
        if (s == "F") sdc_cap_unit = 1.0;
    }
    if (obj.resistance.has_value()) {
        auto s = *obj.resistance;
        if (s == "Ohm") sdc_res_unit = 1.0;
        if (s == "kOhm") sdc_res_unit = 1e3;
        if (s == "MOhm") sdc_res_unit = 1e6;
    }
    if (sdc_time_unit.has_value()) printf("sdc time unit: %.2E\n", *sdc_time_unit);
    if (sdc_cap_unit.has_value()) printf("sdc capacitance unit: %.2E\n", *sdc_cap_unit);
    if (sdc_res_unit.has_value()) printf("sdc resistance unit: %.2E\n", *sdc_res_unit);
}

// Sets input delay on pins or input ports relative to a clock signal.
void GTDatabase::_read_sdc(sdc::SetInputDelay& obj) {
    assert(obj.delay_value && obj.port_pin_list);

    auto mask = sdc::TimingMask(obj.min, obj.max, obj.rise, obj.fall);

    std::visit(Functors{[&](sdc::AllInputs&) {
                            for (auto& pi : primary_inputs) {
                                for_each_el_rf_if(el, rf, (mask | el) && (mask | rf)) {
                                    float delay = *obj.delay_value;
                                    if (sdc_time_unit.has_value()) delay = delay * *sdc_time_unit / time_unit;
                                    timing_raw_db.pinAT[pi][(el << 1) + rf] = delay;
                                }
                            }
                        },
                        [&](sdc::GetPorts& get_ports) {
                            for (auto& port : get_ports.ports) {
                                if (auto itr = primary_input2pin_id.find(port); itr != primary_input2pin_id.end()) {
                                    for_each_el_rf_if(el, rf, (mask | el) && (mask | rf)) {
                                        float delay = *obj.delay_value;
                                        if (sdc_time_unit.has_value()) delay = delay * *sdc_time_unit / time_unit;
                                        timing_raw_db.pinAT[itr->second][(el << 1) + rf] = delay;
                                    }
                                } else {
                                    printf(obj.command, ": port ", std::quoted(port), " not found");
                                }
                            }
                        },
                        [](auto&&) { assert(false); }},
               *obj.port_pin_list);
}

// Sets input transition on pins or input ports relative to a clock signal.
void GTDatabase::_read_sdc(sdc::SetInputTransition& obj) {
    assert(obj.transition && obj.port_list);

    auto mask = sdc::TimingMask(obj.min, obj.max, obj.rise, obj.fall);

    std::visit(Functors{[&](sdc::AllInputs&) {
                            for (auto& pi : primary_inputs) {
                                for_each_el_rf_if(el, rf, (mask | el) && (mask | rf)) {
                                    float transition = *obj.transition;
                                    if (sdc_time_unit.has_value()) transition = transition * *sdc_time_unit / time_unit;
                                    timing_raw_db.pinSlew[pi][(el << 1) + rf] = transition;
                                }
                            }
                        },
                        [&](sdc::GetPorts& get_ports) {
                            for (auto& port : get_ports.ports) {
                                if (auto itr = primary_input2pin_id.find(port); itr != primary_input2pin_id.end()) {
                                    for_each_el_rf_if(el, rf, (mask | el) && (mask | rf)) {
                                        float transition = *obj.transition;
                                        if (sdc_time_unit.has_value()) transition = transition * *sdc_time_unit / time_unit;
                                        timing_raw_db.pinSlew[itr->second][(el << 1) + rf] = transition;
                                    }
                                } else {
                                    printf(obj.command, ": port ", std::quoted(port), " not found");
                                }
                            }
                        },
                        [](auto&&) { assert(false); }},
               *obj.port_list);
}

// Sets clock latencies on clock pins, assign (pin_name, delay) into GTDatabase::clk_pin_names2clock_latencies
void GTDatabase::_read_sdc(sdc::SetClockLatency& obj) {
    assert(obj.delay && obj.object_list);

    // std::cout << "_read_sdc SetClockLatency: " << obj.command << std::endl;
    logger.verbose("_read_sdc SetClockLatency: %s", obj.command);

    std::visit(Functors{[&](sdc::GetPins& get_pins) {
                            // Handle get_pins command
                            for (const auto& pin : get_pins.pins) {
                                clk_pin_names2clock_latencies[pin] = obj.delay.value();
                                logger.info("Set clock latency on pin %s: %.3f", pin.c_str(), obj.delay.value());
                            }
                        },
                        [](auto&&) { std::cout << "Unsupported command in SetClockLatency" << std::endl; }},
            *obj.object_list);
}

// Sets input transition on pins or input ports relative to a clock signal.
void GTDatabase::_read_sdc(sdc::SetDrivingCell& obj) {
    assert((obj.transitions[0] || obj.transitions[1]) && obj.port_list);

    auto mask = sdc::TimingMask(obj.min, obj.max, obj.rise, obj.fall);

    std::visit(Functors{[&](sdc::AllInputs&) {
                            for (auto& pi : primary_inputs) {
                                for_each_el_rf_if(el, rf, (mask | el) && (mask | rf)) {
                                    float transition = *obj.transitions[el];
                                    if (sdc_time_unit.has_value()) transition = transition * *sdc_time_unit / time_unit;
                                    timing_raw_db.pinSlew[pi][(el << 1) + rf] = transition;
                                }
                            }
                        },
                        [&](sdc::GetPorts& get_ports) {
                            for (auto& port : get_ports.ports) {
                                if (auto itr = primary_input2pin_id.find(port); itr != primary_input2pin_id.end()) {
                                    for_each_el_rf_if(el, rf, (mask | el) && (mask | rf)) {
                                        float transition = *obj.transitions[el];
                                        if (sdc_time_unit.has_value()) transition = transition * *sdc_time_unit / time_unit;
                                        timing_raw_db.pinSlew[itr->second][(el << 1) + rf] = transition;
                                    }
                                } else {
                                    printf(obj.command, ": port ", std::quoted(port), " not found");
                                }
                            }
                        },
                        [](auto&&) { assert(false); }},
               *obj.port_list);
}

// Sets output delay on pins or input ports relative to a clock signal.
void GTDatabase::_read_sdc(sdc::SetOutputDelay& obj) {
    assert(obj.delay_value && obj.port_pin_list);

    if (clocks.find(obj.clock) == clocks.end()) {
        printf(obj.command, ": clock ", std::quoted(obj.clock), " not found");
        return;
    }

    auto& clock = clocks.at(obj.clock);

    auto mask = sdc::TimingMask(obj.min, obj.max, obj.rise, obj.fall);

    std::visit(Functors{[&](sdc::AllOutputs&) {
                            for (auto& po : primary_outputs) {
                                for_each_el_rf_if(el, rf, (mask | el) && (mask | rf)) {
                                    float delay = *obj.delay_value;
                                    if (sdc_time_unit.has_value()) delay = delay * *sdc_time_unit / time_unit;
                                    timing_raw_db.pinRAT[po][(el << 1) + rf] = el == MIN ? -delay : clock.period() - delay;
                                }
                            }
                        },
                        [&](sdc::GetPorts& get_ports) {
                            for (auto& port : get_ports.ports) {
                                if (auto itr = primary_output2pin_id.find(port); itr != primary_output2pin_id.end()) {
                                    for_each_el_rf_if(el, rf, (mask | el) && (mask | rf)) {
                                        float delay = *obj.delay_value;
                                        if (sdc_time_unit.has_value()) delay = delay * *sdc_time_unit / time_unit;
                                        timing_raw_db.pinRAT[itr->second][(el << 1) + rf] = el == MIN ? -delay : clock.period() - delay;
                                    }
                                } else {
                                    printf(obj.command, ": port ", std::quoted(port), " not found");
                                }
                            }
                        },
                        [](auto&&) { assert(false); }},
               *obj.port_pin_list);
}

// Sets the load attribute to a specified value on specified ports and nets.
void GTDatabase::_read_sdc(sdc::SetLoad& obj) {
    assert(obj.value && obj.objects);

    auto mask = sdc::TimingMask(obj.min, obj.max, std::nullopt, std::nullopt);

    std::visit(Functors{[&](sdc::AllOutputs&) {
                            for (auto& po : primary_outputs) {
                                for_each_el_rf_if(el, rf, (mask | el) && (mask | rf)) {
                                    float load = *obj.value;
                                    if (sdc_res_unit.has_value()) load = load * *sdc_res_unit / res_unit;
                                    timing_raw_db.pinLoad[po][(el << 1) + rf] = load;
                                }
                            }
                        },
                        [&](sdc::GetPorts& get_ports) {
                            for (auto& port : get_ports.ports) {
                                if (auto itr = primary_output2pin_id.find(port); itr != primary_output2pin_id.end()) {
                                    for_each_el_rf_if(el, rf, (mask | el) && (mask | rf)) {
                                        float load = *obj.value;
                                        if (sdc_res_unit.has_value()) load = load * *sdc_res_unit / res_unit;
                                        timing_raw_db.pinLoad[itr->second][(el << 1) + rf] = load;
                                    }
                                } else {
                                    printf(obj.command, ": port ", std::quoted(port), " not found");
                                }
                            }
                        },
                        [](auto&&) { assert(false); }},
               *obj.objects);
}

void GTDatabase::_read_sdc(sdc::CreateClock& obj) {
    assert(obj.period && !obj.name.empty());

    // create clock from given sources
    if (obj.port_pin_list) {
        std::visit(Functors{[&](sdc::GetPorts& get_ports) {
                                auto& ports = get_ports.ports;
                                assert(ports.size() == 1);
                                if (auto itr = primary_input2pin_id.find(ports.front()); itr != primary_input2pin_id.end()) {
                                    clocks.try_emplace(obj.name, obj.name, itr->second, *obj.period);
                                } else {
                                    printf(obj.command, ": port ", std::quoted(ports.front()), " not found");
                                }
                            },
                            [](auto&&) { assert(false); }},
                   *obj.port_pin_list);
    }
    // create virtual clock
    else {
        clocks.try_emplace(obj.name, obj.name, *obj.period);
    }
}

TimingTorchRawDB::TimingTorchRawDB(torch::Tensor node_lpos_init_,
                                   torch::Tensor node_size_,
                                   torch::Tensor pin_rel_lpos_,
                                   torch::Tensor pin_id2node_id_,
                                   torch::Tensor pin_id2net_id_,
                                   torch::Tensor node2pin_list_,
                                   torch::Tensor node2pin_list_end_,
                                   torch::Tensor hyperedge_list_,
                                   torch::Tensor hyperedge_list_end_,
                                   torch::Tensor net_mask_,
                                   int num_movable_nodes_,
                                   float scale_factor_,
                                   int microns_,
                                   float wire_resistance_per_micron_,
                                   float wire_capacitance_per_micron_) {
    node_lpos_init = node_lpos_init_;
    node_size = node_size_;
    pin_rel_lpos = pin_rel_lpos_;

    node_size_x = node_size.index({"...", 0}).clone().contiguous();
    node_size_y = node_size.index({"...", 1}).clone().contiguous();
    init_x = node_lpos_init.index({"...", 0}).clone().contiguous();
    init_y = node_lpos_init.index({"...", 1}).clone().contiguous();
    pin_offset_x = pin_rel_lpos.index({"...", 0}).clone().contiguous();
    pin_offset_y = pin_rel_lpos.index({"...", 1}).clone().contiguous();
    x = init_x.clone().contiguous();
    y = init_y.clone().contiguous();

    num_nodes = node_size.size(0);
    num_pins = pin_id2node_id_.size(0);
    num_nets = hyperedge_list_end_.size(0);
    num_movable_nodes = num_movable_nodes_;
    net_mask = net_mask_;

    pinAT = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(node_size.device()))).contiguous();
    pinRAT = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kFloat32).device(torch::Device(node_size.device()))).contiguous();
    at_prefix_pin = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kInt32).device(torch::Device(node_size.device()))).contiguous();
    at_prefix_arc = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kInt32).device(torch::Device(node_size.device()))).contiguous();
    at_prefix_attr = torch::zeros({num_pins, NUM_ATTR}, torch::dtype(torch::kInt32).device(torch::Device(node_size.device()))).contiguous();

    // For differentiable timing
    pinAT_LSE = torch::zeros({num_pins, 2}, torch::dtype(torch::kFloat32).device(torch::Device(node_size.device()))).contiguous();
    pinSlack_grad = torch::zeros({num_pins, 2}, torch::dtype(torch::kFloat32).device(torch::Device(node_size.device()))).contiguous();

    flat_node2pin_start_map = torch::cat({torch::zeros({1}, torch::dtype(torch::kInt32).device(torch::Device(node_size.device()))), node2pin_list_end_}, 0).to(torch::kInt32).contiguous();
    flat_node2pin_map = node2pin_list_.to(torch::kInt32);
    pin2node_map = pin_id2node_id_.to(torch::kInt32);

    flat_net2pin_start_map = torch::cat({torch::zeros({1}, torch::dtype(torch::kInt32).device(torch::Device(node_size.device()))), hyperedge_list_end_}, 0).to(torch::kInt32).contiguous();
    flat_net2pin_map = hyperedge_list_.to(torch::kInt32);
    pin2net_map = pin_id2net_id_.to(torch::kInt32);

    num_threads = std::max(6, 1);
    scale_factor = scale_factor_;
    microns = microns_;
    wire_resistance_per_micron = wire_resistance_per_micron_;
    wire_capacitance_per_micron = wire_capacitance_per_micron_;
}

void TimingTorchRawDB::commit_from(torch::Tensor x_, torch::Tensor y_) {
    // commit external pos to original pos
    init_x.index({torch::indexing::Slice(0, num_movable_nodes)}).data().copy_(x_.index({torch::indexing::Slice(0, num_movable_nodes)}));
    init_y.index({torch::indexing::Slice(0, num_movable_nodes)}).data().copy_(y_.index({torch::indexing::Slice(0, num_movable_nodes)}));
    x.index({torch::indexing::Slice(0, num_movable_nodes)}).data().copy_(x_.index({torch::indexing::Slice(0, num_movable_nodes)}));
    y.index({torch::indexing::Slice(0, num_movable_nodes)}).data().copy_(y_.index({torch::indexing::Slice(0, num_movable_nodes)}));
}

torch::Tensor TimingTorchRawDB::get_curr_cposx() { return x + node_size_x / 2; }
torch::Tensor TimingTorchRawDB::get_curr_cposy() { return y + node_size_y / 2; }
torch::Tensor TimingTorchRawDB::get_curr_lposx() { return x; }
torch::Tensor TimingTorchRawDB::get_curr_lposy() { return y; }

void GTDatabase::updateCellTimingData(const std::string& cellName, 
                                     const std::string& oldCellType, 
                                     const std::string& newCellType) {
    // Find the cell in rawdb
    db::Cell* cell = rawdb.getCell(cellName);
    if (!cell) {
        logger.error("Cell not found: %s", cellName.c_str());
        return;
    }
    
    // Get the gpdb node corresponding to this cell
    int gpdb_id = cell->gpdb_id;
    if (gpdb_id < 0 || gpdb_id >= cell_node_type_map.size()) {
        logger.error("Invalid gpdb_id for cell: %s", cellName.c_str());
        return;
    }
    
    // Get old and new libcell IDs
    int old_libcell_id = cell_node_type_map[gpdb_id];
    int new_libcell_id = cell->ctype()->libcell();
    
    if (old_libcell_id == new_libcell_id) {
        // No change needed
        return;
    }
    
    // Update the cell node type mapping
    cell_node_type_map[gpdb_id] = new_libcell_id;
    
    // Update timing_arc_id_map for this cell's pins
    auto& node = gpdb.getNodes()[gpdb_id];
    
    for_each_el(el) {
        for (int pin_id : node.pins()) {
            // Update LUT data for arcs involving this pin
            // Instead of changing timing_arc_id_map, we update the actual LUT data
            for (int arc_idx = 0; arc_idx < num_arcs; arc_idx++) {
                // Check if this arc belongs to the current cell
                bool arc_belongs_to_cell = false;
                int from_pin = timing_arc_from_pin_id[arc_idx];
                int to_pin = timing_arc_to_pin_id[arc_idx];
                
                // Check if either from_pin or to_pin belongs to this cell
                for (int cell_pin_id : node.pins()) {
                    if (from_pin == cell_pin_id || to_pin == cell_pin_id) {
                        arc_belongs_to_cell = true;
                        break;
                    }
                }
                
                if (!arc_belongs_to_cell) {
                    continue;
                }
                
                // This arc belongs to the changed cell, update its LUT data
                int timing_arc_map_idx = arc_idx * 2 + el; // Each arc has 2 entries (MIN, MAX)
                
                if (timing_arc_map_idx >= timing_arc_id_map.size()) {
                    continue;
                }
                
                // Get the old timing arc index (this stays the same)
                int old_timing_arc_idx = timing_arc_id_map[timing_arc_map_idx];
                if (old_timing_arc_idx == -1) {
                    continue; // No timing arc was assigned
                }
                
                // Get the old timing arc to understand what we're looking for
                TimingArc* old_timing_arc = liberty_timing_arcs[old_timing_arc_idx];
                string from_port_name = old_timing_arc->from_port_->name;
                string to_port_name = old_timing_arc->to_port_->name;
                
                // Find the corresponding timing arc in the new cell type
                TimingArc* new_timing_arc = nullptr;
                
                // Get the range of ports for the new cell type
                int new_cell_port_start = liberty_cell_type2port_list_end[new_libcell_id];
                int new_cell_port_end = liberty_cell_type2port_list_end[new_libcell_id + 1];
                
                // Search through all ports in the new cell type
                for (int port_idx = new_cell_port_start; port_idx < new_cell_port_end; port_idx++) {
                    // Get timing arcs for this port in the current split (el)
                    int timing_start = liberty_port2timing_list_end[2 * port_idx + el];
                    int timing_end = liberty_port2timing_list_end[2 * port_idx + el + 1];
                    
                    // Search through timing arcs for this port
                    for (int timing_idx = timing_start; timing_idx < timing_end; timing_idx++) {
                        TimingArc* candidate_arc = liberty_timing_arcs[timing_idx];
                        
                        // Check if this timing arc matches the old one by port names and timing sense
                        if (candidate_arc->from_port_->name == from_port_name &&
                            candidate_arc->to_port_->name == to_port_name &&
                            candidate_arc->timing_sense_ == old_timing_arc->timing_sense_ &&
                            !is_redundant_timing(candidate_arc, el)) {
                            new_timing_arc = candidate_arc;
                            break;
                        }
                    }
                    
                    if (new_timing_arc != nullptr) break;
                }
                
                // If exact match not found, try relaxed matching (same ports, any timing sense)
                if (new_timing_arc == nullptr) {
                    for (int port_idx = new_cell_port_start; port_idx < new_cell_port_end; port_idx++) {
                        int timing_start = liberty_port2timing_list_end[2 * port_idx + el];
                        int timing_end = liberty_port2timing_list_end[2 * port_idx + el + 1];
                        
                        for (int timing_idx = timing_start; timing_idx < timing_end; timing_idx++) {
                            TimingArc* candidate_arc = liberty_timing_arcs[timing_idx];
                            
                            if (candidate_arc->from_port_->name == from_port_name &&
                                candidate_arc->to_port_->name == to_port_name &&
                                !is_redundant_timing(candidate_arc, el)) {
                                new_timing_arc = candidate_arc;
                                logger.warning("Relaxed timing arc match for cell %s: %s->%s (timing sense mismatch)", 
                                           cellName.c_str(), from_port_name.c_str(), to_port_name.c_str());
                                break;
                            }
                        }
                        
                        if (new_timing_arc != nullptr) break;
                    }
                }
                
                // Store the timing arc for LUT update
                if (new_timing_arc != nullptr) {
                    // Store the mapping for later LUT data update
                    updated_timing_arcs.push_back({old_timing_arc_idx, new_timing_arc});
                    logger.debug("Will update LUT data for cell %s arc %d: %s->%s", 
                                cellName.c_str(), old_timing_arc_idx,
                                from_port_name.c_str(), to_port_name.c_str());
                } else {
                    logger.error("No matching timing arc found for cell %s: %s->%s", 
                                cellName.c_str(), from_port_name.c_str(), to_port_name.c_str());
                }
            }
            
            // Update pin capacitance for this pin
            int pin_id2port_start = liberty_cell_type2port_list_end[new_libcell_id];
            int pin_id2port_offset = pin_id2port_offset_id[pin_id];
            int port_id = pin_id2port_start + pin_id2port_offset;
            
            // Get new liberty cell data
            auto new_liberty_cell = cell_libs_[el]->get_cell(newCellType);
            if (new_liberty_cell && pin_id2port_offset < new_liberty_cell->ports_.size()) {
                LibertyPort* liberty_port = new_liberty_cell->ports_[pin_id2port_offset];
                logger.debug("Updated pin capacitance for pin %d in cell %s from [%f, %f, %f] to [%f, %f, %f]", 
                    pin_id, cellName.c_str(), 
                    pin_capacitance[pin_id * (NUM_ATTR + 2) + el * 3 + 0],
                    pin_capacitance[pin_id * (NUM_ATTR + 2) + el * 3 + 1],
                    pin_capacitance[pin_id * (NUM_ATTR + 2) + el * 3 + 2],
                    liberty_port->port_capacitance_[0].value_or(nanf("")),
                    liberty_port->port_capacitance_[1].value_or(nanf("")),
                    liberty_port->port_capacitance_[2].value_or(0.0f));
                pin_capacitance[pin_id * (NUM_ATTR + 2) + el * 3 + 0] = liberty_port->port_capacitance_[0].value_or(nanf(""));
                pin_capacitance[pin_id * (NUM_ATTR + 2) + el * 3 + 1] = liberty_port->port_capacitance_[1].value_or(nanf(""));
                pin_capacitance[pin_id * (NUM_ATTR + 2) + el * 3 + 2] = liberty_port->port_capacitance_[2].value_or(0.0f);
                
            }
        }
    }
    
    logger.debug("Updated timing data for cell %s changed from %s to %s", 
                cellName.c_str(), oldCellType.c_str(), newCellType.c_str());
}

void GTDatabase::updateLUTData() {
    if (updated_timing_arcs.empty()) {
        logger.info("No timing arc updates to apply to LUT data");
        return;
    }
    
    logger.info("Updating LUT data for %zu timing arcs", updated_timing_arcs.size());
    
    // Store the updates for later GPU allocator update
    lut_updates_pending = updated_timing_arcs;
    
    for (const auto& update : updated_timing_arcs) {
        int arc_idx = update.old_timing_arc_idx;
        TimingArc* new_timing_arc = update.new_timing_arc;
        
        // Replace the timing arc pointer in the liberty_timing_arcs array
        if (arc_idx >= 0 && arc_idx < liberty_timing_arcs.size()) {
            TimingArc* old_timing_arc = liberty_timing_arcs[arc_idx];
            liberty_timing_arcs[arc_idx] = new_timing_arc;
            
            logger.debug("Queued LUT update for timing arc %d: %s->%s with new cell type data", 
                       arc_idx, 
                       old_timing_arc->from_port_->name.c_str(),
                       old_timing_arc->to_port_->name.c_str());
        } else {
            logger.error("Invalid timing arc index %d for LUT update", arc_idx);
        }
    }
    
    // Clear the updates after storing them
    updated_timing_arcs.clear();
    
    logger.info("LUT data updates queued - will be applied to GPU allocator");
}



}  // namespace gt