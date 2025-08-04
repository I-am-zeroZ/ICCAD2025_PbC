#include <filesystem>
#include <iostream>
#include <fstream>
#include <string>
#include <vector>
#include <unordered_map>
#include <unordered_set>
#include <map>
#include <algorithm>
#include <cassert>
#include <sstream>
#include <regex>

#define LOG(x) std::cout << "[LOG] " << x << std::endl;


std::string readFile(std::filesystem::path path)
{
    // Open the stream to 'lock' the file.
    std::ifstream f(path, std::ios::in | std::ios::binary);

    // Obtain the size of the file.
    const auto sz = std::filesystem::file_size(path);

    // Create a buffer.
    std::string result(sz, '\0');

    // Read the whole file into the buffer.
    f.read(result.data(), sz);

    return result;
}

enum class ObjectType {
    GATE,
    MODULE,
    ENDMODULE,
    WIRE,
    INPUT,
    OUTPUT,
    INOUT,
    ASSIGN,
    IF,
    UNKNOWN,
};

ObjectType getObjectType(const std::string &token, std::vector<std::string> &tokens) {
    //get string before " "
    auto pos = token.find(" ");
    std::string type = token.substr(0, pos);
    if (type == "module") {
        tokens.push_back(type);
        tokens.push_back(token.substr(pos + 1));
        return ObjectType::MODULE;
    } else if (type == "endmodule") {
        tokens.push_back(type);
        return ObjectType::ENDMODULE;
    } else if (type == "wire") {
        tokens.push_back(type);
        tokens.push_back(token.substr(pos + 1));
        return ObjectType::WIRE;
    } else if (type == "input") {
        tokens.push_back(type);
        tokens.push_back(token.substr(pos + 1));
        return ObjectType::INPUT;
    } else if (type == "output") {
        tokens.push_back(type);
        tokens.push_back(token.substr(pos + 1));
        return ObjectType::OUTPUT;
    } else if (type == "inout") {
        tokens.push_back(type);
        tokens.push_back(token.substr(pos + 1));
        return ObjectType::INOUT;
    } else if (type == "assign") {
        tokens.push_back(type);
        tokens.push_back(token.substr(pos + 1));
        return ObjectType::ASSIGN;
    } else if (type == "if") {
        tokens.push_back(type);
        tokens.push_back(token.substr(pos + 1));
        return ObjectType::IF;
    } else {
        // find first "("
        auto pos_left_paren = token.find("(");
        // find last ")"
        auto pos_right_paren = token.find_last_of(")");
        if (pos_left_paren != std::string::npos && pos_right_paren != std::string::npos) {
            // check if the format is "GATE_TYPE GATE_NAME (ports)"
            // split the token using " "
            // std::vector<std::string> tokens;
            int last_space_pos = 0;
            for (int i = 0; i < token.size(); i++) {
                if (pos_left_paren <= i && i <= pos_right_paren) {
                    continue;
                }
                if (token[i] == ' ') {
                    tokens.push_back(token.substr(last_space_pos, i - last_space_pos));
                    last_space_pos = i + 1;
                }
            }
            if (last_space_pos < token.size()) {
                tokens.push_back(token.substr(last_space_pos));
            }
            // LOG("tokens: " << tokens.size());
            // for (const auto &t : tokens) {
            //     LOG(t);
            // }
            if (tokens.size() == 3) {
                return ObjectType::GATE;
            }
        }
        return ObjectType::UNKNOWN;
    }
}

int main(int argc, char *argv[]) {
    if (argc != 2) {
        std::cerr << "Usage: " << argv[0] << " <verilog_file>" << std::endl;
        return 1;
    }

    std::string verilog_file = argv[1];
    std::string all_contents = readFile(verilog_file);
    // read all the lines and split it using ";"
    std::vector<std::string> objects;
    std::stringstream ss(all_contents);
    std::string token;
    std::unordered_map<std::string, std::vector<std::string>> wire_map_to_gate;
    std::unordered_set<std::string> cell_list;
    while (std::getline(ss, token, ';')) {
        // remove leading and trailing space
        
        if (token.size() > 0) {
            objects.push_back(token);
        }
    }
    #pragma omp parallel for
    for (int i = 0; i < objects.size(); i++) {
        auto &token = objects[i];
        // remove description
        // First remove /* */ comments
        std::string::size_type st, ed;
        while ((st = token.find("/*")) != std::string::npos) {
            if ((ed = token.find("*/", st)) != std::string::npos) {
                token.erase(st, ed - st + 2);
            } else {
                // If no closing */, erase to the ed
                token.erase(st);
                break;
            }
        }
        
        // Then remove // comments
        if ((st = token.find("//")) != std::string::npos) {
            // find /n
            auto ed = token.find("\n", st);
            token.erase(st, ed - st + 1);
        }

        token.erase(0, token.find_first_not_of(" \t\n\r\f\v"));
        token.erase(token.find_last_not_of(" \t\n\r\f\v") + 1);
        // merge multiple spaces into one
        token = std::regex_replace(token, std::regex("\\s+"), " ");
    }
    LOG("number of objects: " << objects.size());
    int num_pins = 0;
    for (const auto &obj : objects) {
        std::vector<std::string> tokens;
        auto type = getObjectType(obj, tokens);
        if (type == ObjectType::GATE) {
            cell_list.insert(tokens[1]);
            auto &pin_list = tokens[2];
            /*
            .A1(n_7110),
            .A2(n_6878),
            .A3(n_6062),
            .B1(n_6112),
            .B2(n_3466));
            */
            // Split using . first, and split using ()
            std::string current_wire;
            std::string current_pin;
            bool is_in_pin = false;
            bool is_in_wire = false;
            for (int i = 0; i < pin_list.size(); i++) {
                if (pin_list[i] == ' ') {
                    continue;
                }
                if (pin_list[i] == '.') {
                    is_in_pin = true;
                    current_pin.clear();
                    continue;
                }
                if (is_in_pin) {
                    if (pin_list[i] == '(') {
                        is_in_wire = true;
                        current_wire.clear();
                        num_pins++;
                        continue;
                    } else if (pin_list[i] == ')') {
                        is_in_wire = false;
                        wire_map_to_gate[current_wire].push_back(current_pin);
                        // LOG("Add wire: " << current_wire << " to gate: " << tokens[1] << " with pin: " << current_pin);
                        continue;
                    } else if (is_in_wire) {
                        current_wire += pin_list[i];
                    } else {
                        current_pin += pin_list[i];
                    }
                }
            }
        }
    }

    // Get distribution of wire_map_to_gate
    std::map<int, std::vector<std::string>> wire_degree_distribution;
    // LOG(wire_degree_distribution[1]);
    for (auto &[wire, pins] : wire_map_to_gate) {
        wire_degree_distribution[pins.size()].push_back(wire);
    }
    for (auto &[degree, wires] : wire_degree_distribution) {
        LOG("Wire degree: " << degree << ", count: " << wires.size());
        if (degree > 20) {
            for (auto &wire : wires) {
                std::cout << wire << " ";
            }
            std::cout << std::endl;
        }
    }
    // print num pins
    LOG("Number of pins: " << num_pins);
    LOG("Number of cells: " << cell_list.size());
    LOG("Number of nets: " << wire_map_to_gate.size());
    // identify the objects
    // std::unordered_map<std::string, std::string> objects;
    // for (const auto &line : lines) {
    //     // split the line using " "
    //     std::stringstream ss(line);
    //     std::string token;
    //     while (std::getline(ss, token, ' ')) {
    //         objects[token] = token;
    //     }
    // }
    
}