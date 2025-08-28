#!/bin/bash
# Script to run Xplace unittest for all testcases
# Tests both run.sh and deployed version functionality

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$WORKSPACE_ROOT"

echo "=========================================="
echo "Xplace Testcase Validation Suite"
echo "=========================================="
echo "Workspace: $WORKSPACE_ROOT"
echo "Test Directory: $SCRIPT_DIR"
echo "Python: $(python3 --version)"
echo "Date: $(date)"
echo ""

# Check if Python test file exists
if [ ! -f "$SCRIPT_DIR/test_xplace_all_testcases.py" ]; then
    echo "ERROR: test_xplace_all_testcases.py not found in $SCRIPT_DIR!"
    exit 1
fi

# Make test file executable
chmod +x "$SCRIPT_DIR/test_xplace_all_testcases.py"

# Run the tests
echo "Starting test execution..."
echo "This may take several minutes depending on the number of testcases..."
echo ""

# Run with timeout to prevent hanging
timeout 3600 python3 "$SCRIPT_DIR/test_xplace_all_testcases.py"

# Check if test report was generated
if [ -f "test_report.json" ]; then
    echo ""
    echo "Test report generated: test_report.json"
    
    # Show quick summary if jq is available
    if command -v jq &> /dev/null; then
        echo ""
        echo "Quick Summary:"
        echo "  Success Rate: $(jq -r '.success_rate' test_report.json)%"
        echo "  Total Tests: $(jq -r '.total_tests' test_report.json)"
        echo "  Failures: $(jq -r '.failures' test_report.json)"
        echo "  Errors: $(jq -r '.errors' test_report.json)"
    fi
fi

echo ""
echo "Test execution completed!"
echo "Check the output above and test_report.json for detailed results."
