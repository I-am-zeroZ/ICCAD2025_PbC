# Xplace Testcase Validation Suite

## Overview

This test suite provides comprehensive testing for the Xplace placement tool to ensure it works correctly on all available testcases. It validates both the development version (using `run.sh`) and the deployed production version.

## Test Files

Located in the `tests/` directory:

- **`test_xplace_all_testcases.py`** - Main unittest file containing all test cases
- **`run_tests.sh`** - Bash script to execute the tests with proper setup
- **`TEST_README.md`** - This documentation file
- **`test_report.json`** - Generated test report with detailed results

## Test Coverage

### Testcases Tested
The suite tests all testcases in the `artifacts/` directory, excluding:
- `ASAP7` (system dependency)
- `openRoad_eval_script` (evaluation script, not a testcase)

**Included testcases:**
- `ac97_top`
- `aes`
- `aes_cipher_top`  
- `ariane`
- `des`
- `pci_bridge32`

### Test Categories

1. **Integration Tests** (`TestXplaceIntegration`)
   - Testcase discovery validation
   - Artifacts structure verification
   - Workspace structure validation

2. **Development Version Tests** (`TestRunShScript`)
   - Tests `run.sh` script functionality
   - Requires ASAP7 directory to be present
   - Validates output DEF file generation
   - Tests individual and batch testcase execution

3. **Deployed Version Tests** (`TestDeployedVersion`)
   - Tests the deployed solution in `solution/` directory
   - Requires running `deploy.sh` first
   - Validates solution DEF file generation
   - Tests deployed run.sh with weight parameters

## Usage

### Prerequisites

1. **For Development Version Tests:**
   ```bash
   # Ensure ASAP7 is available
   ls artifacts/ASAP7  # Should exist
   ```

2. **For Deployed Version Tests:**
   ```bash
   # Build and deploy the solution first
   bash deploy.sh artifacts/ASAP7
   ```

### Running Tests

#### Quick Start
```bash
# From workspace root
bash tests/run_tests.sh

# Or from tests directory
cd tests
bash run_tests.sh
```

#### Manual Execution
```bash
# Run tests directly (from workspace root)
python3 tests/test_xplace_all_testcases.py

# Or from tests directory
cd tests
python3 test_xplace_all_testcases.py

# Run specific test class (from workspace root)
python3 -m unittest tests.test_xplace_all_testcases.TestXplaceIntegration -v
python3 -m unittest tests.test_xplace_all_testcases.TestRunShScript -v
python3 -m unittest tests.test_xplace_all_testcases.TestDeployedVersion -v
```

#### Run Single Testcase
```bash
# Test specific design with development version (from workspace root)
python3 -m unittest tests.test_xplace_all_testcases.TestRunShScript.test_run_sh_single_testcase -v

# Test specific design with deployed version  
python3 -m unittest tests.test_xplace_all_testcases.TestDeployedVersion.test_deployed_single_testcase -v
```

### Test Configuration

The test suite uses default timing weights but can be modified in the test file:

```python
cls.default_weights = {
    "timing_weight": 1.0,
    "power_weight": 1.0, 
    "hpwl_weight": 1.0
}
```

### Timeouts

- Small testcases: 300 seconds (5 minutes)
- Large testcases (e.g., `ariane`): 600 seconds (10 minutes)
- Overall test suite: 3600 seconds (1 hour)

## Test Results

### Success Criteria

1. **Development Version (`run.sh`):**
   - Script executes without errors (return code 0)
   - Output DEF file is generated in `result/{design}_eval_0.85/output/`
   - DEF file has non-zero size

2. **Deployed Version:**
   - Script executes without errors (return code 0)
   - Solution DEF file is generated as `{design}.sol.def`
   - Changelist file is created as `{design}.sol.changelist`
   - Both files have appropriate content

### Failure Tolerance

The test suite allows for up to 1 testcase failure per version to account for:
- Known problematic designs (e.g., `ariane` may have issues)
- System-specific issues
- Timing-sensitive operations

### Output Files

- **Test Report:** `test_report.json` - JSON format with detailed results and extracted metrics
- **Solution Files:** Generated in `solution/` directory for deployed tests
- **Result Files:** Generated in `result/` directory for development tests

### Metrics Reporting

The test suite now extracts and reports key performance metrics from each test run:

**Execution Metrics:**
- **Wall-Clock Execution Time** - Total time for run.sh command execution (includes setup, I/O, etc.)
- **Internal Placement Times** - GP Time, DP Time, Total Placement Time (from Xplace output)
- **HPWL** (Half-Perimeter Wire Length) for GP and DP
- **Displacement** (average cell movement)
- **TNS/WNS** (Total/Worst Negative Slack) for early and late timing
- **Overflow** percentage

**Metrics are displayed in real-time during test execution and saved in the JSON report for later analysis.**

## Test Report Format

```json
{
  "timestamp": "2024-01-01 12:00:00",
  "total_tests": 10,
  "failures": 0,
  "errors": 0,
  "success_rate": 100.0,
  "details": {
    "failures": [],
    "errors": []
  },
  "metrics": [
    {
      "design_name": "aes",
      "version": "run.sh",
      "wall_clock_time": 67.890,
      "total_place_time": 45.234,
      "gp_time": 43.131,
      "dp_time": 1.166,
      "dp_hpwl": 1.95e+07,
      "gp_hpwl": 1.79e+07,
      "displacement": 0.123456,
      "tns_late_dp": -1234.56,
      "wns_late_dp": -0.832,
      "overflow": 0.0145
    }
  ]
}
```

## Troubleshooting

### Common Issues

1. **ASAP7 Not Found:**
   ```
   ASAP7 directory not found - required for run.sh tests
   ```
   - Ensure `artifacts/ASAP7` exists
   - Check if ASAP7 was properly extracted/linked

2. **Deployed Solution Not Found:**
   ```
   Deployed solution not found - run deploy.sh first
   ```
   - Run `bash deploy.sh artifacts/ASAP7` to create deployed solution

3. **Timeout Issues:**
   - Large designs may take longer than expected
   - Increase timeout values in test file if needed
   - Check system resources (CPU, memory)

4. **Permission Issues:**
   ```bash
   chmod +x test_xplace_all_testcases.py
   chmod +x run_tests.sh
   ```

### Test Debugging

Enable verbose output:
```bash
python3 test_xplace_all_testcases.py -v
```

Run specific failing test:
```bash
python3 -m unittest test_xplace_all_testcases.TestRunShScript.test_run_sh_all_testcases -v
```

Check individual testcase:
```bash
# Test single design manually
bash run.sh artifacts/aes artifacts/ASAP7

# Check output
ls result/aes_eval_0.85/output/
```

## Integration with CI/CD

The test suite can be integrated into continuous integration:

```yaml
# Example GitHub Actions step
- name: Test Xplace
  run: |
    cd xplace_workspace
    bash run_tests.sh
    # Check test results
    if [ -f test_report.json ]; then
      python3 -c "
      import json
      with open('test_report.json') as f:
        report = json.load(f)
      if report['success_rate'] < 90:
        exit(1)
      "
    fi
```

## Contributing

When adding new testcases:

1. Add testcase directory to `artifacts/`
2. Ensure required files (.def, .lef, .sdc) are present
3. Update expected testcase list in test file if needed
4. Run test suite to validate new testcase

When modifying test suite:

1. Follow unittest conventions
2. Maintain backward compatibility
3. Update documentation
4. Test both development and deployed versions
