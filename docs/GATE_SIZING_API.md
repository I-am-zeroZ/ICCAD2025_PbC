# Gate Sizing API Documentation

This document describes the gate sizing functionality added to Xplace, which allows changing cell types during global placement to optimize timing and power consumption.

## Overview

The gate sizing system consists of several components:

1. **GateSizer** - Python class that manages cell type changes and power-based optimization
2. **Database::changeCellType()** - C++ method that safely changes cell types
3. **GPUTimer timing updates** - Methods to update LUT tables and timing data structures
4. **Integration with GP flow** - Automatic gate sizing during timing optimization

## Key Features

- **Safe cell type changes**: Validates pin compatibility and updates all related data structures
- **Power-based optimization**: Size cells based on power consumption targets
- **Timing database synchronization**: Automatically updates capacitance and timing arc mappings
- **LUT table updates**: Refreshes lookup tables for correct timing analysis
- **Adaptive sizing**: Size cells based on timing slack (upsize critical, downsize non-critical)
- **Integration with GP**: Seamless integration into the global placement timing optimization loop

## API Reference

### GateSizer Class

The main interface for gate sizing operations.

#### Constructor

```python
gate_sizer = GateSizer(rawdb, gpdb, gputimer=None)
```

**Parameters:**
- `rawdb`: Raw database containing cell and net information
- `gpdb`: GPU database for placement operations
- `gputimer`: GPU timer for timing analysis (optional)

#### Methods

##### `change_cell_type(cell_name: str, new_cell_type: str) -> bool`

Changes a cell to a specific cell type.

**Parameters:**
- `cell_name`: Name of the cell to change
- `new_cell_type`: Target cell type name

**Returns:**
- `True` if successful, `False` otherwise

**Example:**
```python
success = gate_sizer.change_cell_type("u_cpu/nand_gate_1", "NAND2X4")
```

##### `change_cell_type_by_power(cell_name: str, target_power: float) -> bool`

Changes a cell to the best matching size based on target power consumption.

**Parameters:**
- `cell_name`: Name of the cell to change
- `target_power`: Target power consumption

**Returns:**
- `True` if successful, `False` otherwise

**Example:**
```python
success = gate_sizer.change_cell_type_by_power("u_cpu/buffer_1", 0.001)
```

##### `increase_cell_size(cell_name: str) -> bool`

Increases a cell to the next larger size variant (higher power consumption).
Note: This only updates CPU data. Call `commit_timing_updates()` to sync to GPU.

**Parameters:**
- `cell_name`: Name of the cell to upsize

**Returns:**
- `True` if successful, `False` if already at maximum size or error

**Example:**
```python
success = gate_sizer.increase_cell_size("u_cpu/u_alu/and_gate_42")
```

##### `decrease_cell_size(cell_name: str) -> bool`

Decreases a cell to the next smaller size variant (lower power consumption).
Note: This only updates CPU data. Call `commit_timing_updates()` to sync to GPU.

**Parameters:**
- `cell_name`: Name of the cell to downsize

**Returns:**
- `True` if successful, `False` if already at minimum size or error

##### `get_cell_type(cell_name: str) -> str`

Gets the current cell type name for a cell.

**Parameters:**
- `cell_name`: Name of the cell

**Returns:**
- Current cell type name, or empty string if not found

##### `get_available_cell_sizes(cell_name: str) -> List[str]`

Gets all available size variants for a cell.

**Parameters:**
- `cell_name`: Name of the cell

**Returns:**
- List of available cell type names

**Example:**
```python
sizes = gate_sizer.get_available_cell_sizes("u_cpu/buffer_1")
# Returns: ["BUFX1", "BUFX2", "BUFX4", "BUFX8"]
```

##### `get_cell_power(cell_type_name: str) -> float`

Gets the power consumption of a cell type.

**Parameters:**
- `cell_type_name`: Name of the cell type

**Returns:**
- Power consumption, or -1.0 if not found

##### `get_best_cell_size_by_power(cell_name: str, target_power: float) -> str`

Finds the best cell size that matches the target power.

**Parameters:**
- `cell_name`: Name of the cell
- `target_power`: Target power consumption

**Returns:**
- Best matching cell type name, or empty string if not found

##### `commit_timing_updates() -> bool`

Commits all pending timing updates from CPU to GPU.

**Returns:**
- `True` if gputimer is available and commit successful, `False` otherwise

**Note:** This method must be called after making cell type changes to ensure timing analysis is correct.

##### `size_cells_by_power_budget(cell_names: List[str], power_budget: float, auto_commit: bool = False) -> Dict[str, str]`

Sizes multiple cells to fit within a power budget.
Note: Call `commit_timing_updates()` after this method to sync to GPU.

**Parameters:**
- `cell_names`: List of cell names to size
- `power_budget`: Total power budget
- `auto_commit`: If True, automatically commit timing updates to GPU

**Returns:**
- Dictionary mapping cell names to their new cell types

**Example:**
```python
result = gate_sizer.size_cells_by_power_budget(["cell1", "cell2", "cell3"], 0.01, auto_commit=True)
```

##### `adaptive_sizing_by_slack(cell_slack_pairs: List[Tuple[str, float]], slack_threshold: float = 0.0, auto_commit: bool = False) -> Dict[str, str]`

Adaptively sizes cells based on their timing slack.
Note: Call `commit_timing_updates()` after this method to sync to GPU.

**Parameters:**
- `cell_slack_pairs`: List of (cell_name, slack) tuples
- `slack_threshold`: Slack threshold - positive means timing is good, negative means violation
- `auto_commit`: If True, automatically commit timing updates to GPU

**Returns:**
- Dictionary mapping cell names to their final cell types ("upsized" or "downsized")

**Example:**
```python
cell_slacks = [("cell1", -0.1), ("cell2", 0.2), ("cell3", -0.05)]
result = gate_sizer.adaptive_sizing_by_slack(cell_slacks, slack_threshold=0.0)
```

##### `write_cell_type_changes(filename: str)`

Writes cell type changes to a file.

**Parameters:**
- `filename`: Output file name

##### `revert_cell_type_changes(reset_changes: bool)`

Reverts cell type changes.

**Parameters:**
- `reset_changes`: Whether to reset the changes tracking

### C++ Integration

#### Database::changeCellType()

Low-level C++ method that performs the actual cell type change.

```cpp
bool Database::changeCellType(const string& cellName, const string& newCellTypeName, bool updateMapping = true);
```

**Features:**
- Validates pin compatibility (count, names, directions)
- Updates reference counts
- Recreates pins with new capacitance information
- Provides detailed error logging

#### Database::increaseCellSize() / Database::decreaseCellSize()

Methods to increase or decrease cell size by one step.

```cpp
string Database::increaseCellSize(const string& cellName);  // Returns new cell type name
string Database::decreaseCellSize(const string& cellName);  // Returns new cell type name
```

#### GPUTimer Methods

##### `update_timing_luts_for_cell_change()`

Updates timing LUTs when a cell type changes.

```cpp
void updateTimingLUTsForCellChange(const std::string& cellName, 
                                 const std::string& oldCellType, 
                                 const std::string& newCellType);
```

##### `commit_update_cell_timing_data()`

Commits all timing database updates.

```cpp
void commitUpdateCellTimingData();
```

## Integration with Global Placement

Gate sizing can be enabled during global placement by setting the `--enable_gate_sizing` flag:

```bash
python main.py --enable_gate_sizing --timing_opt --design_name your_design
```

### Command Line Options

- `--enable_gate_sizing`: Enable gate sizing optimization (default: False)
- `--optimize_critical_timing`: Optimize timing critical paths by upsizing (default: False)
- `--gate_sizing_frequency`: Frequency of gate sizing optimization (every N iterations, default: 10)

When enabled, gate sizing will be performed automatically during timing optimization iterations. Check for `run_placement_nesterov.py` for detailed usage.

## Usage Examples

### Basic Gate Sizing

```python
# Initialize gate sizer
gate_sizer = GateSizer(rawdb, gpdb, gputimer)

# Get information about a cell
current_type = gate_sizer.get_cell_type("u_cpu/critical_gate")
available_sizes = gate_sizer.get_available_cell_sizes("u_cpu/critical_gate")

# Increase cell size
if gate_sizer.increase_cell_size("u_cpu/critical_gate"):
    print("Successfully increased cell size")

# Commit changes
gate_sizer.commit_timing_updates()
```

### Power-Based Optimization

```python
# Get timing before optimization
gputimer.update_timing(node_pos)
wns_before, tns_before = gputimer.report_timing_slack()[2:4]

# Size cells to meet power budget
cell_names = ["cell1", "cell2", "cell3"]
result = gate_sizer.size_cells_by_power_budget(cell_names, power_budget=0.01, auto_commit=True)

# Check improvement
wns_after, tns_after = gputimer.report_timing_slack()[2:4]
print(f"WNS improvement: {wns_after - wns_before:.3f}ns")
```

### Adaptive Sizing Based on Slack

```python
# Get cell slack information from timing analysis
cell_slack_pairs = [
    ("critical_cell1", -0.15),  # Timing violation
    ("critical_cell2", -0.08),  # Timing violation
    ("non_critical_cell1", 0.3),  # Good timing
    ("non_critical_cell2", 0.5)   # Good timing
]

# Perform adaptive sizing
result = gate_sizer.adaptive_sizing_by_slack(cell_slack_pairs, slack_threshold=0.0, auto_commit=True)

# Check results
for cell_name, action in result.items():
    print(f"Cell {cell_name}: {action}")
```

### Batch Operations

```python
# Get critical cells (implementation depends on your analysis)
critical_cells = ["gate1", "gate2", "gate3"]

# Resize multiple cells
changes_made = 0
for cell_name in critical_cells:
    if gate_sizer.increase_cell_size(cell_name):
        changes_made += 1

# Commit all changes at once
if changes_made > 0:
    gate_sizer.commit_timing_updates()
    print(f"Optimized {changes_made} critical cells")
```

## Implementation Details

### Data Structure Updates

When a cell type is changed, the following data structures are updated:

1. **Cell object**: Cell type pointer and pins
2. **Reference counts**: Usage counts for old and new cell types  
3. **Pin capacitances**: Updated based on new cell type liberty data
4. **cell_node_type_map**: Maps cells to library cell IDs for timing analysis
5. **Timing arcs**: Re-extracted for the changed cells
6. **LUT tables**: Refreshed with new timing data

### Validation

The system performs extensive validation:

- Pin compatibility (count, names, directions)
- Cell function compatibility (can't change AND to OR)
- Fixed cell restrictions (fixed cells cannot be resized)
- Library availability (target cell type must exist)
- Power consumption validation

### Error Handling

- Detailed error logging for debugging
- Graceful fallback on validation failures
- Transaction-like behavior (changes are atomic)

## Performance Considerations

- **Batch commits**: Group multiple cell changes before committing
- **Selective updates**: Only affected timing arcs are re-computed
- **Incremental analysis**: Timing is updated incrementally when possible
- **Memory management**: Proper cleanup of old pin objects
- **Power-based optimization**: Efficient cell size selection based on power targets

## Limitations

1. **Pin compatibility**: Can only change between compatible cell types (same pins)
2. **Function preservation**: Cannot change cell logic function (AND to OR, etc.)
3. **Fixed cells**: Cannot resize fixed or macro cells
4. **Library constraints**: Target cell types must exist in the liberty library
5. **Power data**: Requires liberty file with power information

## Troubleshooting

### Common Issues

1. **Pin mismatch errors**: Ensure source and target cell types have identical pin interfaces
2. **Library not found**: Verify liberty file contains the target cell type
3. **Timing inconsistency**: Always call `commit_timing_updates()` after changes
4. **Performance issues**: Use batch operations for multiple changes
5. **Power data missing**: Ensure liberty file includes power consumption data

### Debug Information

Enable verbose logging to see detailed information:

```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

## Future Enhancements

- **Vt swapping**: Support for threshold voltage optimization
- **Multi-objective optimization**: Balance timing, power, and area
- **ML-guided sizing**: Use machine learning for sizing decisions
- **Incremental LUT updates**: More efficient timing table updates
- **Constraint handling**: Support for max transition and capacitance constraints
- **Power-aware placement**: Integrate power optimization with placement

## See Also

- `examples/gate_sizing_example.py` - Complete working example
- `src/core/gate_sizer.py` - Main implementation
- `cpp_to_py/gputimer/core/GPUTimer.cpp` - C++ timing integration
- `cpp_to_py/common/db/Database.cpp` - C++ cell type change implementation
- `src/run_placement_nesterov.py` - GP flow integration example