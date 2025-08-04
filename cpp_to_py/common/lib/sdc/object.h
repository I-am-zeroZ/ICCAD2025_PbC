#pragma once

#include "tokenizer.h"

namespace gt::sdc {

struct CurrentDesign {};

struct AllClocks {};

struct GetClocks {
    std::vector<std::string> clocks;
};

struct AllInputs {};

struct AllOutputs {};

struct GetPorts {
    std::vector<std::string> ports;
};

struct GetCells {
    std::vector<std::string> cells;
};

struct GetPins {
    std::vector<std::string> pins;
};

struct GetNets {
    std::vector<std::string> nets;
};

struct GetLibs {
    std::vector<std::string> libs;
};

struct GetLibCells {};

struct GetLibPins {};

struct AllRegisters {};

using Object = std::variant<CurrentDesign,
                            GetClocks,
                            AllClocks,
                            GetPorts,
                            AllInputs,
                            AllOutputs,
                            GetPins,
                            GetCells,
                            GetNets,
                            GetLibs,
                            GetLibCells,
                            GetLibPins,
                            AllRegisters>;

enum ObjectType {
    Current_Design,
    Get_Clocks,
    All_Clocks,
    Get_Ports,
    All_Inputs,
    All_Outputs,
    Get_Pins,
    Get_Cells,
    Get_Nets,
    Get_Libs,
    Get_Lib_Cells,
    Get_Lib_Pins,
    All_Registers
};

Object parse_port(const std::string&, ObjectType type = ObjectType::Get_Ports);
};  // namespace gt::sdc
