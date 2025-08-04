CXX = g++
CXXFLAGS = -std=c++17 -O3 -fopenmp

OBJS = cell_degree_analysis-lef net_degree_analysis-verilog

all: $(OBJS)

net_degree_analysis-verilog: net_degree_analysis-verilog.cpp
	$(CXX) $(CXXFLAGS) -o $@ $<

cell_degree_analysis-lef: cell_degree_analysis-lef.cpp
	$(CXX) $(CXXFLAGS) -o $@ $<

clean:
	rm -f $(OBJS)