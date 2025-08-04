#!/usr/bin/env python3
"""
Script to find the best target density for each design in a benchmark using TNS as the optimization metric.

This script searches for the optimal target_density parameter by running
main.py with different density values and measuring the timing quality via TNS (Total Negative Slack).
The density search range is from 0.1 to 1.0 with steps of 0.05.
Each configuration is run three times to get an average result.
The best density is determined by the highest (least negative) TNS late value.

Usage:
    python tool/find_best_density.py --benchmark ispd2015_fix [--design_name specific_design]
    
If no design_name is specified, it will run on all designs in the benchmark.
Note: This script enables timing optimization (--timing_opt) to obtain TNS/WNS metrics.
"""

import os
import sys
import argparse
import subprocess
import numpy as np
import pandas as pd
import time
from pathlib import Path

# Add parent directory to path to import utils
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils.get_design_params import find_benchmark, get_single_design_params


def run_placement_with_density(benchmark, design_name, target_density, run_id, dataset_root="data/raw", 
                              num_threads=8, gpu=0, result_dir="density_search_results"):
    """
    Run main.py with specified target density and return placement metrics.
    
    Args:
        benchmark: Target benchmark name
        design_name: Design name to run
        target_density: Target density value (0.1-1.0)
        run_id: Run identifier for multiple runs
        dataset_root: Root directory of datasets
        num_threads: Number of threads to use
        gpu: GPU ID to use
        result_dir: Directory to store results
        
    Returns:
        dict: Placement metrics including TNS, WNS, HPWL, overflow, and runtime
    """
    
    # Create unique experiment ID
    exp_id = f"density_{target_density:.2f}_run_{run_id}_{design_name}"
    
    # Prepare command with timing optimization enabled for TNS metric
    cmd = [
        "python", "main.py",
        "--dataset_root", dataset_root,
        "--dataset", benchmark,
        "--design_name", design_name,
        "--target_density", str(target_density),
        "--num_threads", str(num_threads),
        "--gpu", str(gpu),
        "--exp_id", exp_id,
        "--result_dir", result_dir,
        "--write_placement", "False",  # Don't write placement files to save space
        "--draw_placement", "False",   # Don't draw placement figures
        "--deterministic", "True",     # Ensure reproducible results
        "--timing_opt", "True",         # Enable timing optimization to get TNS/WNS metrics
        "--mixed_size", "True"          # Enable mixed-size placement
    ]
    
    try:
        print(f"Running: {design_name} with density {target_density:.2f} (run {run_id})")
        
        # Run the command and capture output
        start_time = time.time()
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)  # 1 hour timeout
        end_time = time.time()
        
        if result.returncode != 0:
            print(f"Error running {design_name} with density {target_density:.2f}:")
            print(f"STDERR: {result.stderr}")
            return None
            
        # Parse output to extract metrics
        output_lines = result.stdout.split('\n')
        
        # Look for key metrics in the output
        dp_hpwl = None
        gp_hpwl = None
        overflow = None
        gp_time = None
        dp_time = None
        wns_early_dp = None
        tns_early_dp = None
        wns_late_dp = None
        tns_late_dp = None
        
        for line in output_lines:
            if "After GP, best solution eval, exact HPWL:" in line:
                # Parse: "[  31.640] After GP, best solution eval, exact HPWL: 1.787435E+07 exact Overflow: 0.1491"
                try:
                    # Extract HPWL value
                    hpwl_part = line.split("exact HPWL:")[1].split("exact Overflow:")[0].strip()
                    gp_hpwl = float(hpwl_part)
                    
                    # Extract overflow value
                    overflow_part = line.split("exact Overflow:")[1].strip()
                    overflow = float(overflow_part)
                except (ValueError, IndexError) as e:
                    print(f"Warning: Could not parse GP metrics from line: {line}")
                    print(f"Error: {e}")
            elif "GP Time:" in line and "LG Time:" in line:
                # Parse: "[  56.975] GP Time: 43.1310 LG Time: 0.9218 DP Time: 1.1660 Total Place Time: 55.8872"
                try:
                    parts = line.split()
                    for i, part in enumerate(parts):
                        if part == "Time:" and i > 0 and i < len(parts) - 1:
                            if parts[i-1] == "GP":
                                gp_time = float(parts[i+1])
                            elif parts[i-1] == "DP":
                                dp_time = float(parts[i+1])
                except (ValueError, IndexError) as e:
                    print(f"Warning: Could not parse timing from line: {line}")
                    print(f"Error: {e}")
            elif "After DP, HPWL:" in line:
                # Parse: "[  53.190] After DP, HPWL: 1.959704E+07"
                parts = line.split("After DP, HPWL:")
                if len(parts) >= 2:
                    dp_hpwl_str = parts[1].strip()
                    try:
                        dp_hpwl = float(dp_hpwl_str)
                    except ValueError:
                        print(f"Warning: Could not parse DP HPWL from: {dp_hpwl_str}")
            elif "exact HPWL:" in line and "After DP" in line:
                # Fallback parsing for older format
                parts = line.split()
                for i, part in enumerate(parts):
                    if part == "HPWL:" and i < len(parts) - 1:
                        dp_hpwl = float(parts[i+1])
                        break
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
                                wns_early_dp = float(early_values[0])
                                tns_early_dp = float(early_values[1])
                        
                        # Parse late timing
                        late_part = parts[1]
                        if "late WNS/TNS:" in late_part:
                            late_values_str = late_part.split("late WNS/TNS:")[1].split("(ns)")[0].strip()
                            late_values = late_values_str.split("/")
                            if len(late_values) == 2:
                                wns_late_dp = float(late_values[0])
                                tns_late_dp = float(late_values[1])
                except (ValueError, IndexError) as e:
                    print(f"Warning: Could not parse timing metrics from line: {line}")
                    print(f"Error: {e}")
        
        total_time = end_time - start_time
        
        # Debug output for missing values
        missing_values = []
        if dp_hpwl is None: missing_values.append("dp_hpwl")
        if gp_hpwl is None: missing_values.append("gp_hpwl") 
        if overflow is None: missing_values.append("overflow")
        if tns_late_dp is None: missing_values.append("tns_late_dp")
        if wns_late_dp is None: missing_values.append("wns_late_dp")
        
        if missing_values:
            print(f"Warning: Missing values for {design_name} density {target_density:.2f}: {missing_values}")
        
        return {
            'design_name': design_name,
            'target_density': target_density,
            'run_id': run_id,
            'dp_hpwl': dp_hpwl,
            'gp_hpwl': gp_hpwl,
            'overflow': overflow,
            'gp_time': gp_time,
            'dp_time': dp_time,
            'total_time': total_time,
            'wns_early_dp': wns_early_dp,
            'tns_early_dp': tns_early_dp,
            'wns_late_dp': wns_late_dp,
            'tns_late_dp': tns_late_dp,
            'success': True
        }
        
    except subprocess.TimeoutExpired:
        print(f"Timeout for {design_name} with density {target_density:.2f} (run {run_id})")
        return {
            'design_name': design_name,
            'target_density': target_density,
            'run_id': run_id,
            'success': False,
            'error': 'timeout'
        }
    except Exception as e:
        print(f"Exception for {design_name} with density {target_density:.2f}: {str(e)}")
        return {
            'design_name': design_name,
            'target_density': target_density,
            'run_id': run_id,
            'success': False,
            'error': str(e)
        }


def find_best_density_for_design(benchmark, design_name, dataset_root="data/raw", 
                                num_runs=3, num_threads=8, gpu=0, result_dir="density_search_results"):
    """
    Find the best target density for a specific design.
    
    Args:
        benchmark: Target benchmark name
        design_name: Design name to optimize
        dataset_root: Root directory of datasets
        num_runs: Number of runs per density setting
        num_threads: Number of threads to use
        gpu: GPU ID to use
        result_dir: Directory to store results
        
    Returns:
        dict: Best density and corresponding metrics
    """
    
    # Define density search range
    density_range = np.arange(0.1, 1.05, 0.05)  # 0.1 to 1.0 with step 0.05
    
    all_results = []
    
    for target_density in density_range:
        print(f"\n=== Testing density {target_density:.2f} for {design_name} ===")
        
        run_results = []
        for run_id in range(num_runs):
            result = run_placement_with_density(
                benchmark, design_name, target_density, run_id, 
                dataset_root, num_threads, gpu, result_dir
            )
            if result and result['success']:
                run_results.append(result)
                all_results.append(result)
                print(f"Successfully run {run_id} for density {target_density:.2f}, TNS: {result['tns_late_dp']:.4f}ns, WNS: {result['wns_late_dp']:.4f}ns, HPWL: {result['dp_hpwl']:.2e}, Time: {result['total_time']:.2f}s")
            else:
                print(f"Failed run {run_id} for density {target_density:.2f}")
        
        if len(run_results) > 0:
            # Calculate average metrics for this density
            avg_dp_hpwl = np.mean([r['dp_hpwl'] for r in run_results if r['dp_hpwl'] is not None])
            avg_overflow = np.mean([r['overflow'] for r in run_results if r['overflow'] is not None])
            avg_total_time = np.mean([r['total_time'] for r in run_results])
            avg_tns_late = np.mean([r['tns_late_dp'] for r in run_results if r['tns_late_dp'] is not None])
            avg_wns_late = np.mean([r['wns_late_dp'] for r in run_results if r['wns_late_dp'] is not None])
            
            print(f"Density {target_density:.2f}: avg_tns_late={avg_tns_late:.4f}ns, avg_wns_late={avg_wns_late:.4f}ns, avg_dp_hpwl={avg_dp_hpwl:.2e}, avg_overflow={avg_overflow:.4f}, avg_time={avg_total_time:.2f}s")
        else:
            print(f"All runs failed for density {target_density:.2f}")
    
    # Convert results to DataFrame and save
    if all_results:
        df = pd.DataFrame(all_results)
        output_file = f"{result_dir}/density_search_{benchmark}_{design_name}.csv"
        os.makedirs(result_dir, exist_ok=True)
        df.to_csv(output_file, index=False)
        print(f"\nDetailed results saved to: {output_file}")
        
        # Analyze results to find best density
        successful_results = df[df['success'] == True].copy()
        if len(successful_results) > 0:
            # Group by density and calculate averages
            density_summary = successful_results.groupby('target_density').agg({
                'tns_late_dp': ['mean', 'std'],
                'wns_late_dp': ['mean', 'std'],
                'dp_hpwl': ['mean', 'std'],
                'overflow': ['mean', 'std'],
                'total_time': ['mean', 'std']
            }).round(6)
            
            # Flatten column names
            density_summary.columns = ['_'.join(col).strip() for col in density_summary.columns]
            
            # Find best density (minimum average TNS late - better timing)
            # TNS is typically negative, so we want the value closest to 0 (maximum TNS)
            best_density = density_summary['tns_late_dp_mean'].idxmax()
            best_metrics = density_summary.loc[best_density]
            
            print(f"\n=== Best density for {design_name}: {best_density:.2f} ===")
            print(f"Average TNS Late: {best_metrics['tns_late_dp_mean']:.4f} ± {best_metrics['tns_late_dp_std']:.4f} ns")
            print(f"Average WNS Late: {best_metrics['wns_late_dp_mean']:.4f} ± {best_metrics['wns_late_dp_std']:.4f} ns")
            print(f"Average DP HPWL: {best_metrics['dp_hpwl_mean']:.2e} ± {best_metrics['dp_hpwl_std']:.2e}")
            print(f"Average Overflow: {best_metrics['overflow_mean']:.4f} ± {best_metrics['overflow_std']:.4f}")
            print(f"Average Time: {best_metrics['total_time_mean']:.2f} ± {best_metrics['total_time_std']:.2f}s")
            
            # Save summary
            summary_file = f"{result_dir}/density_summary_{benchmark}_{design_name}.csv"
            density_summary.to_csv(summary_file)
            print(f"Summary saved to: {summary_file}")
            
            return {
                'design_name': design_name,
                'best_density': best_density,
                'best_tns_late': best_metrics['tns_late_dp_mean'],
                'best_wns_late': best_metrics['wns_late_dp_mean'],
                'best_dp_hpwl': best_metrics['dp_hpwl_mean'],
                'best_overflow': best_metrics['overflow_mean'],
                'best_time': best_metrics['total_time_mean']
            }
    
    return None


def main():
    parser = argparse.ArgumentParser(description='Find best target density for placement designs')
    parser.add_argument('--benchmark', type=str, required=True,
                       help='Target benchmark (e.g., ispd2015_fix, ispd2018, etc.)')
    parser.add_argument('--design_name', type=str, default=None,
                       help='Specific design name (if not provided, run on all designs)')
    parser.add_argument('--dataset_root', type=str, default='data/raw',
                       help='Root directory of datasets')
    parser.add_argument('--num_runs', type=int, default=3,
                       help='Number of runs per density setting for averaging')
    parser.add_argument('--num_threads', type=int, default=8,
                       help='Number of threads to use')
    parser.add_argument('--gpu', type=int, default=0,
                       help='GPU ID to use')
    parser.add_argument('--result_dir', type=str, default='density_search_results',
                       help='Directory to store results')
    
    args = parser.parse_args()
    
    # Validate benchmark
    try:
        root, all_designs = find_benchmark(args.dataset_root, args.benchmark)
        print(f"Found benchmark {args.benchmark} at: {root}")
        print(f"Available designs: {all_designs}")
    except Exception as e:
        print(f"Error finding benchmark {args.benchmark}: {e}")
        return
    
    # Determine which designs to run
    if args.design_name:
        if args.design_name not in all_designs:
            print(f"Error: Design {args.design_name} not found in benchmark {args.benchmark}")
            print(f"Available designs: {all_designs}")
            return
        designs_to_run = [args.design_name]
    else:
        designs_to_run = all_designs
    
    print(f"Will run density search on {len(designs_to_run)} design(s): {designs_to_run}")
    
    # Create result directory
    os.makedirs(args.result_dir, exist_ok=True)
    
    # Run density search for each design
    all_best_results = []
    
    for design_name in designs_to_run:
        print(f"\n{'='*60}")
        print(f"Starting density search for design: {design_name}")
        print(f"{'='*60}")
        
        try:
            best_result = find_best_density_for_design(
                args.benchmark, design_name, args.dataset_root,
                args.num_runs, args.num_threads, args.gpu, args.result_dir
            )
            
            if best_result:
                all_best_results.append(best_result)
                print(f"Completed density search for {design_name}")
            else:
                print(f"Failed to find best density for {design_name}")
                
        except Exception as e:
            print(f"Error processing design {design_name}: {e}")
            continue
    
    # Save overall summary
    if all_best_results:
        overall_summary = pd.DataFrame(all_best_results)
        summary_file = f"{args.result_dir}/best_densities_{args.benchmark}.csv"
        overall_summary.to_csv(summary_file, index=False)
        
        print(f"\n{'='*60}")
        print("FINAL SUMMARY")
        print(f"{'='*60}")
        print(overall_summary.to_string(index=False))
        print(f"\nOverall summary saved to: {summary_file}")
    else:
        print("No successful results obtained.")


if __name__ == "__main__":
    main()
