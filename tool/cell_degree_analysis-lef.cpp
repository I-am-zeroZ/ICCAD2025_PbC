#include <iostream>
#include <fstream>
#include <string>
#include <string_view>
#include <vector>
#include <map>
#include <unordered_set>
#include <queue>
#include <stack>
#include <algorithm>
#include <cmath>
#include <ctime>

int main(int argc, char* argv[]) {
    if (argc < 2) {
        std::cerr << "Usage: " << argv[0] << " <input_file1> <input_file2> ..." << std::endl;
        return 1;
    }

    std::vector<std::string> input_files;
    for (int i = 1; i < argc; ++i) {
        input_files.push_back(argv[i]);
    }

    std::map<int, std::vector<std::string>> cell_degree_map;

    for (const auto& input_file : input_files) {
        std::ifstream file(input_file);
        std::string line;
        std::string cell_name;
        bool in_macro_def = false;
        int port_count = 0;
        while (std::getline(file, line)) {
            if (line.length() >= 5 && line.substr(0, 5) == "MACRO") {
                in_macro_def = true;
                cell_name = line.substr(6);
                port_count = 0;
            }
            if (line.length() >= 3 && line.substr(0, 3) == "END") {
                cell_degree_map[port_count].push_back(cell_name);
                in_macro_def = false;
            }
            if (in_macro_def && line.length() >= 5 && line.substr(0, 5) == "  PIN") {
                std::string port_name = line.substr(6);
                if (port_name == "VDD" || port_name == "VSS") {
                    continue;
                }
                port_count++;
            }
        }
    }
    for (const auto& [degree, vec] : cell_degree_map) {
        std::cout << degree << " " << vec.size() << std::endl;
    }
    for (const auto& [degree, vec] : cell_degree_map) {
        std::cout << "--------------------------------" << std::endl;
        std::cout << "Degree: " << degree << std::endl;
        for (const auto& cell : vec) {
            std::cout << cell << std::endl;
        }
    }
}