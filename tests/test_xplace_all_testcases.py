#!/usr/bin/env python3
"""
Unittest for Xplace to test all testcases in artifacts directory.
Tests both run.sh script and deployed version functionality.

This test suite:
1. Tests all testcases in artifacts/ directory (excluding ASAP7 and openRoad_eval_script)
2. Validates both development (run.sh) and deployed versions
3. Checks for successful execution and output file generation
4. Verifies basic functionality across all supported designs

Test cases: ac97_top, aes, aes_cipher_top, ariane, des, pci_bridge32
"""

import unittest
import os
import sys
import subprocess
import tempfile
import shutil
import json
import time
from pathlib import Path
from typing import List, Tuple, Dict


class XplaceTestCase(unittest.TestCase):
    """Base test case for Xplace functionality"""
    
    @classmethod
    def setUpClass(cls):
        """Set up test environment"""
        # Get workspace root from the parent directory of unittest folder
        cls.workspace_root = Path(__file__).parent.parent.absolute()
        cls.artifacts_dir = cls.workspace_root / "artifacts"
        cls.solution_dir = cls.workspace_root / "solution"
        cls.result_dir = cls.workspace_root / "result"
        
        # Get all testcases (excluding ASAP7 and openRoad_eval_script)
        cls.testcases = [
            d.name for d in cls.artifacts_dir.iterdir() 
            if d.is_dir() and d.name not in ["ASAP7", "openRoad_eval_script"]
        ]
        
        print(f"Found testcases: {cls.testcases}")
        
        # Check if ASAP7 exists for run.sh tests
        cls.asap7_path = cls.artifacts_dir / "ASAP7"
        cls.has_asap7 = cls.asap7_path.exists()
        
        # Check if solution is deployed
        cls.has_deployed_solution = (cls.solution_dir / "main" / "main").exists()
        
        print(f"ASAP7 available: {cls.has_asap7}")
        print(f"Deployed solution available: {cls.has_deployed_solution}")
        
        # Timing weights for testing
        cls.default_weights = {
            "timing_weight": 1.0,
            "power_weight": 1.0,
            "hpwl_weight": 1.0
        }
        
        # Initialize metrics storage
        cls.all_metrics = []
        
    def setUp(self):
        """Set up each test"""
        # Change to workspace root for consistency
        os.chdir(self.workspace_root)
        
    def tearDown(self):
        """Clean up after each test"""
        pass
        
    def check_output_file(self, design_name: str, exp_id: str) -> bool:
        """Check if output DEF file was generated successfully"""
        output_path = self.result_dir / exp_id / "output" / f"placement_{design_name}_dp.def"
        return output_path.exists() and output_path.stat().st_size > 0
        
    def run_command_with_timeout(self, cmd: List[str], timeout: int = 600, cwd: str = None) -> Tuple[int, str, str, float]:
        """Run command with timeout and return returncode, stdout, stderr, execution_time"""
        import time
        try:
            start_time = time.time()
            result = subprocess.run(
                cmd, 
                capture_output=True, 
                text=True, 
                timeout=timeout,
                cwd=cwd or str(self.workspace_root)
            )
            end_time = time.time()
            execution_time = end_time - start_time
            return result.returncode, result.stdout, result.stderr, execution_time
        except subprocess.TimeoutExpired:
            return -1, "", f"Command timed out after {timeout} seconds", timeout
        except Exception as e:
            return -1, "", f"Command failed with exception: {str(e)}", 0.0
    
    def extract_metrics_from_output(self, output: str) -> Dict[str, float]:
        """Extract execution metrics from command output"""
        metrics = {
            'dp_hpwl': None,
            'gp_hpwl': None,
            'overflow': None,
            'gp_time': None,
            'dp_time': None,
            'total_place_time': None,
            'wns_early_dp': None,
            'tns_early_dp': None,
            'wns_late_dp': None,
            'tns_late_dp': None,
            'displacement': None
        }
        
        output_lines = output.split('\n')
        
        for line in output_lines:
            if "After GP, best solution eval, exact HPWL:" in line:
                # Parse: "[  31.640] After GP, best solution eval, exact HPWL: 1.787435E+07 exact Overflow: 0.1491"
                try:
                    # Extract HPWL value
                    hpwl_part = line.split("exact HPWL:")[1].split("exact Overflow:")[0].strip()
                    metrics['gp_hpwl'] = float(hpwl_part)
                    
                    # Extract overflow value
                    overflow_part = line.split("exact Overflow:")[1].strip()
                    metrics['overflow'] = float(overflow_part)
                except (ValueError, IndexError):
                    pass
                    
            elif "GP Time:" in line and "LG Time:" in line and "DP Time:" in line:
                # Parse: "[  56.975] GP Time: 43.1310 LG Time: 0.9218 DP Time: 1.1660 Total Place Time: 55.8872"
                try:
                    parts = line.split()
                    for i, part in enumerate(parts):
                        if part == "Time:" and i > 0 and i < len(parts) - 1:
                            if parts[i-1] == "GP":
                                metrics['gp_time'] = float(parts[i+1])
                            elif parts[i-1] == "DP":
                                metrics['dp_time'] = float(parts[i+1])
                            elif parts[i-1] == "Place" and parts[i-2] == "Total":
                                metrics['total_place_time'] = float(parts[i+1])
                except (ValueError, IndexError):
                    pass
                    
            elif "After DP, HPWL:" in line:
                # Parse: "[  53.190] After DP, HPWL: 1.959704E+07"
                parts = line.split("After DP, HPWL:")
                if len(parts) >= 2:
                    dp_hpwl_str = parts[1].strip()
                    try:
                        metrics['dp_hpwl'] = float(dp_hpwl_str)
                    except ValueError:
                        pass
                        
            elif "early WNS/TNS:" in line and "late WNS/TNS:" in line:
                # Parse timing metrics: "[  69.983] early WNS/TNS: 0.0269/0.0000 (ns) | late WNS/TNS: -0.8312/-14469.6099 (ns)"
                try:
                    # Split by "|" to separate early and late parts
                    parts = line.split("|")
                    if len(parts) >= 2:
                        # Parse early timing
                        early_part = parts[0]
                        if "early WNS/TNS:" in early_part:
                            early_values_str = early_part.split("early WNS/TNS:")[1].split("(ns)")[0].strip()
                            early_values = early_values_str.split("/")
                            if len(early_values) == 2:
                                metrics['wns_early_dp'] = float(early_values[0])
                                metrics['tns_early_dp'] = float(early_values[1])
                        
                        # Parse late timing
                        late_part = parts[1]
                        if "late WNS/TNS:" in late_part:
                            late_values_str = late_part.split("late WNS/TNS:")[1].split("(ns)")[0].strip()
                            late_values = late_values_str.split("/")
                            if len(late_values) == 2:
                                metrics['wns_late_dp'] = float(late_values[0])
                                metrics['tns_late_dp'] = float(late_values[1])
                except (ValueError, IndexError):
                    pass
                    
            elif "displacement avg:" in line:
                # Parse displacement: "displacement avg: 1.234"
                try:
                    displacement_part = line.split("displacement avg:")[1].strip()
                    metrics['displacement'] = float(displacement_part)
                except (ValueError, IndexError):
                    pass
                    
            elif "Displacement" in line and "avg" in line:
                # Alternative displacement format
                try:
                    # Look for patterns like "Displacement avg 1.234" or "avg displacement: 1.234"
                    words = line.split()
                    for i, word in enumerate(words):
                        if "displacement" in word.lower() and i + 1 < len(words):
                            if "avg" in words[i+1] and i + 2 < len(words):
                                metrics['displacement'] = float(words[i+2])
                                break
                        elif word.lower() == "avg" and i + 1 < len(words) and "displacement" in line.lower():
                            metrics['displacement'] = float(words[i+1])
                            break
                except (ValueError, IndexError):
                    pass
        
        return metrics
    
    def report_metrics(self, design_name: str, version: str, metrics: Dict[str, float], wall_clock_time: float = None):
        """Report extracted metrics in a formatted way"""
        print(f"\n--- Metrics for {design_name} ({version}) ---")
        
        # Wall-Clock Execution Time (total run.sh time)
        if wall_clock_time is not None:
            print(f"Wall-Clock Execution Time: {wall_clock_time:.4f} s")
        
        # Internal Execution Times (from Xplace output)
        if metrics['total_place_time'] is not None:
            print(f"Total Placement Time: {metrics['total_place_time']:.4f} s")
        if metrics['gp_time'] is not None:
            print(f"Global Placement Time: {metrics['gp_time']:.4f} s")
        if metrics['dp_time'] is not None:
            print(f"Detail Placement Time: {metrics['dp_time']:.4f} s")
        
        # HPWL (Half-Perimeter Wire Length)
        if metrics['gp_hpwl'] is not None:
            print(f"GP HPWL: {metrics['gp_hpwl']:.2e}")
        if metrics['dp_hpwl'] is not None:
            print(f"DP HPWL: {metrics['dp_hpwl']:.2e}")
        
        # Displacement
        if metrics['displacement'] is not None:
            print(f"Displacement (avg): {metrics['displacement']:.6f}")
        
        # TNS (Total Negative Slack)
        if metrics['tns_late_dp'] is not None:
            print(f"TNS Late: {metrics['tns_late_dp']:.4f} ns")
        if metrics['wns_late_dp'] is not None:
            print(f"WNS Late: {metrics['wns_late_dp']:.4f} ns")
        if metrics['tns_early_dp'] is not None:
            print(f"TNS Early: {metrics['tns_early_dp']:.4f} ns")
        if metrics['wns_early_dp'] is not None:
            print(f"WNS Early: {metrics['wns_early_dp']:.4f} ns")
        
        # Overflow
        if metrics['overflow'] is not None:
            print(f"Overflow: {metrics['overflow']:.6f}")
        
        print(f"--- End Metrics for {design_name} ({version}) ---\n")
        
        # Store metrics for report
        metrics_record = {
            'design_name': design_name,
            'version': version,
            'wall_clock_time': wall_clock_time,
            **metrics
        }
        self.all_metrics.append(metrics_record)


class TestRunShScript(XplaceTestCase):
    """Test the development version using run.sh script"""
    
    def test_run_sh_help(self):
        """Test run.sh displays help message correctly"""
        cmd = ["bash", "run.sh"]
        returncode, stdout, stderr, exec_time = self.run_command_with_timeout(cmd, timeout=10)
        
        # run.sh should exit with code 1 when no arguments provided
        self.assertEqual(returncode, 1)
        self.assertIn("Usage:", stdout + stderr)
        
    def test_run_sh_single_testcase(self):
        """Test run.sh with a single small testcase (aes)"""
        if not self.has_asap7:
            self.skipTest("ASAP7 directory not found - required for run.sh tests")
        if "aes" not in self.testcases:
            self.skipTest("aes testcase not found")
            
        design_path = str(self.artifacts_dir / "aes")
        asap7_path = str(self.asap7_path)
        
        cmd = ["bash", "run.sh", design_path, asap7_path]
        returncode, stdout, stderr, exec_time = self.run_command_with_timeout(cmd, timeout=300)
        
        self.assertEqual(returncode, 0, f"run.sh failed with stderr: {stderr}")
        self.assertIn("Evaluation results are saved in:", stdout)
        
        # Extract and report metrics
        metrics = self.extract_metrics_from_output(stdout)
        self.report_metrics("aes", "run.sh", metrics, exec_time)
        
        # Check output file was generated
        exp_id = "aes_eval_0.85"
        self.assertTrue(
            self.check_output_file("aes", exp_id),
            f"Output DEF file not generated for aes"
        )
        
    def test_run_sh_all_testcases(self):
        """Test run.sh with all available testcases"""
        if not self.has_asap7:
            self.skipTest("ASAP7 directory not found - required for run.sh tests")
        failed_testcases = []
        success_testcases = []
        
        for testcase in self.testcases:
            with self.subTest(testcase=testcase):
                print(f"\n--- Testing {testcase} with run.sh ---")
                
                design_path = str(self.artifacts_dir / testcase)
                asap7_path = str(self.asap7_path)
                
                cmd = ["bash", "run.sh", design_path, asap7_path]
                
                # Use longer timeout for larger designs
                timeout = 600 if testcase in ["ariane"] else 300
                
                returncode, stdout, stderr, exec_time = self.run_command_with_timeout(cmd, timeout=timeout)
                
                if returncode != 0:
                    failed_testcases.append(testcase)
                    print(f"FAILED: {testcase} - Return code: {returncode}")
                    print(f"STDERR: {stderr}")
                    continue
                
                # Extract and report metrics
                metrics = self.extract_metrics_from_output(stdout)
                self.report_metrics(testcase, "run.sh", metrics, exec_time)
                    
                # Check output file was generated
                exp_id = f"{testcase}_eval_0.85"
                if not self.check_output_file(testcase, exp_id):
                    failed_testcases.append(testcase)
                    print(f"FAILED: {testcase} - Output file not generated")
                    continue
                    
                success_testcases.append(testcase)
                print(f"SUCCESS: {testcase}")
        
        print(f"\n--- Run.sh Test Summary ---")
        print(f"Successful testcases: {success_testcases}")
        print(f"Failed testcases: {failed_testcases}")
        
        # Allow some failures for known problematic designs
        max_allowed_failures = 1  # Allow 1 failure for potentially problematic designs like ariane
        self.assertLessEqual(
            len(failed_testcases), 
            max_allowed_failures,
            f"Too many testcases failed with run.sh: {failed_testcases}"
        )


class TestDeployedVersion(XplaceTestCase):
    """Test the deployed version in solution directory"""
    
    def test_deployed_run_sh_help(self):
        """Test deployed run.sh displays help message correctly"""
        if not self.has_deployed_solution:
            self.skipTest("Deployed solution not found - run deploy.sh first")
        cmd = ["bash", "run.sh"]
        returncode, stdout, stderr, exec_time = self.run_command_with_timeout(
            cmd, timeout=10, cwd=str(self.solution_dir)
        )
        
        # Should exit with error when wrong number of arguments
        self.assertNotEqual(returncode, 0)
        self.assertIn("Usage:", stdout + stderr)
        
    def test_deployed_single_testcase(self):
        """Test deployed version with a single small testcase (aes)"""
        if not self.has_deployed_solution:
            self.skipTest("Deployed solution not found - run deploy.sh first")
        if "aes" not in self.testcases:
            self.skipTest("aes testcase not found")
            
        # Check if testcase exists in solution/testcases
        testcase_path = self.solution_dir / "testcases" / "aes"
        if not testcase_path.exists():
            self.skipTest("aes testcase not found in deployed solution")
        
        weights = self.default_weights
        cmd = [
            "bash", "run.sh", 
            "aes",
            str(weights["timing_weight"]),
            str(weights["power_weight"]), 
            str(weights["hpwl_weight"])
        ]
        
        returncode, stdout, stderr, exec_time = self.run_command_with_timeout(
            cmd, timeout=300, cwd=str(self.solution_dir)
        )
        
        self.assertEqual(returncode, 0, f"Deployed run.sh failed with stderr: {stderr}")
        
        # Extract and report metrics
        metrics = self.extract_metrics_from_output(stdout)
        self.report_metrics("aes", "deployed", metrics, exec_time)
        
        # Check solution file was generated
        solution_file = self.solution_dir / "aes.sol.def"
        self.assertTrue(
            solution_file.exists() and solution_file.stat().st_size > 0,
            "Solution DEF file not generated"
        )
        
        # Check changelist file was created
        changelist_file = self.solution_dir / "aes.sol.changelist"
        self.assertTrue(changelist_file.exists(), "Changelist file not generated")
        
    def test_deployed_all_testcases(self):
        """Test deployed version with all available testcases"""
        if not self.has_deployed_solution:
            self.skipTest("Deployed solution not found - run deploy.sh first")
        failed_testcases = []
        success_testcases = []
        
        # Check which testcases are available in deployed solution
        available_testcases = []
        for testcase in self.testcases:
            testcase_path = self.solution_dir / "testcases" / testcase
            if testcase_path.exists():
                available_testcases.append(testcase)
                
        print(f"Available testcases in deployed solution: {available_testcases}")
        
        for testcase in available_testcases:
            with self.subTest(testcase=testcase):
                print(f"\n--- Testing {testcase} with deployed version ---")
                
                weights = self.default_weights
                cmd = [
                    "bash", "run.sh", 
                    testcase,
                    str(weights["timing_weight"]),
                    str(weights["power_weight"]), 
                    str(weights["hpwl_weight"])
                ]
                
                # Use longer timeout for larger designs
                timeout = 600 if testcase in ["ariane"] else 300
                
                returncode, stdout, stderr, exec_time = self.run_command_with_timeout(
                    cmd, timeout=timeout, cwd=str(self.solution_dir)
                )
                
                if returncode != 0:
                    failed_testcases.append(testcase)
                    print(f"FAILED: {testcase} - Return code: {returncode}")
                    print(f"STDERR: {stderr}")
                    continue
                
                # Extract and report metrics
                metrics = self.extract_metrics_from_output(stdout)
                self.report_metrics(testcase, "deployed", metrics, exec_time)
                    
                # Check solution file was generated
                solution_file = self.solution_dir / f"{testcase}.sol.def"
                if not (solution_file.exists() and solution_file.stat().st_size > 0):
                    failed_testcases.append(testcase)
                    print(f"FAILED: {testcase} - Solution file not generated")
                    continue
                    
                success_testcases.append(testcase)
                print(f"SUCCESS: {testcase}")
        
        print(f"\n--- Deployed Version Test Summary ---")
        print(f"Successful testcases: {success_testcases}")
        print(f"Failed testcases: {failed_testcases}")
        
        # Allow some failures for known problematic designs
        max_allowed_failures = 1  # Allow 1 failure for potentially problematic designs
        self.assertLessEqual(
            len(failed_testcases), 
            max_allowed_failures,
            f"Too many testcases failed with deployed version: {failed_testcases}"
        )


class TestXplaceIntegration(XplaceTestCase):
    """Integration tests for Xplace functionality"""
    
    def test_testcases_discovery(self):
        """Test that all expected testcases are found"""
        expected_testcases = ["ac97_top", "aes", "aes_cipher_top", "ariane", "des", "pci_bridge32"]
        
        for expected in expected_testcases:
            self.assertIn(expected, self.testcases, f"Expected testcase {expected} not found")
            
        print(f"All expected testcases found: {self.testcases}")
        
    def test_artifacts_structure(self):
        """Test that artifacts have the expected file structure"""
        required_files = [".def", ".lef", ".sdc", ".v"]  # Basic required files
        
        for testcase in self.testcases:
            testcase_dir = self.artifacts_dir / testcase
            files = [f.name for f in testcase_dir.iterdir() if f.is_file()]
            
            for req_ext in required_files:
                matching_files = [f for f in files if f.endswith(req_ext)]
                self.assertGreater(
                    len(matching_files), 0,
                    f"Testcase {testcase} missing files with extension {req_ext}"
                )
                
    def test_workspace_structure(self):
        """Test that workspace has the expected structure"""
        required_paths = [
            "main.py",
            "run.sh", 
            "deploy.sh",
            "artifacts",
            "src"
        ]
        
        for req_path in required_paths:
            path = self.workspace_root / req_path
            self.assertTrue(path.exists(), f"Required path {req_path} not found")


def create_test_report(test_result, all_metrics):
    """Create a test report"""
    report = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_tests": test_result.testsRun,
        "failures": len(test_result.failures),
        "errors": len(test_result.errors),
        "success_rate": (test_result.testsRun - len(test_result.failures) - len(test_result.errors)) / test_result.testsRun * 100 if test_result.testsRun > 0 else 0,
        "details": {
            "failures": [{"test": str(test), "message": msg} for test, msg in test_result.failures],
            "errors": [{"test": str(test), "message": msg} for test, msg in test_result.errors]
        },
        "metrics": all_metrics
    }
    
    # Save report to workspace root
    workspace_root = Path(__file__).parent.parent.absolute()
    report_file = workspace_root / "test_report.json"
    with open(report_file, 'w') as f:
        json.dump(report, f, indent=2)
    
    print(f"\nTest report saved to: {report_file}")
    return report


if __name__ == "__main__":
    # Configure test verbosity
    verbosity = 2
    
    # Create test suite
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    
    # Add test classes
    suite.addTests(loader.loadTestsFromTestCase(TestXplaceIntegration))
    suite.addTests(loader.loadTestsFromTestCase(TestRunShScript))
    suite.addTests(loader.loadTestsFromTestCase(TestDeployedVersion))
    
    # Run tests
    runner = unittest.TextTestRunner(verbosity=verbosity)
    result = runner.run(suite)
    
    # Collect all metrics from test instances
    all_metrics = []
    for test_case in [TestRunShScript, TestDeployedVersion, TestXplaceIntegration]:
        if hasattr(test_case, 'all_metrics'):
            all_metrics.extend(test_case.all_metrics)
    
    # Create test report
    report = create_test_report(result, all_metrics)
    
    print("\n" + "="*60)
    print("XPLACE TESTCASE VALIDATION SUMMARY")
    print("="*60)
    print(f"Total Tests: {report['total_tests']}")
    print(f"Failures: {report['failures']}")
    print(f"Errors: {report['errors']}")
    print(f"Success Rate: {report['success_rate']:.1f}%")
    
    if report['failures'] > 0:
        print("\nFailures:")
        for failure in report['details']['failures']:
            print(f"  - {failure['test']}")
            
    if report['errors'] > 0:
        print("\nErrors:")
        for error in report['details']['errors']:
            print(f"  - {error['test']}")
    
    # Print metrics summary if available
    if report['metrics']:
        print("\n" + "="*60)
        print("METRICS SUMMARY")
        print("="*60)
        
        # Group metrics by design and version
        metrics_by_design = {}
        for metric in report['metrics']:
            design = metric['design_name']
            version = metric['version']
            key = f"{design} ({version})"
            metrics_by_design[key] = metric
        
        for key, metric in metrics_by_design.items():
            print(f"\n{key}:")
            if metric.get('wall_clock_time') is not None:
                print(f"  Wall-Clock Time: {metric['wall_clock_time']:.4f} s")
            if metric.get('total_place_time') is not None:
                print(f"  Total Placement Time: {metric['total_place_time']:.4f} s")
            if metric.get('dp_hpwl') is not None:
                print(f"  DP HPWL: {metric['dp_hpwl']:.2e}")
            if metric.get('displacement') is not None:
                print(f"  Displacement: {metric['displacement']:.6f}")
            if metric.get('tns_late_dp') is not None:
                print(f"  TNS Late: {metric['tns_late_dp']:.4f} ns")
    
    # Exit with appropriate code
    sys.exit(0 if result.wasSuccessful() else 1)
