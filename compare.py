#!/usr/bin/env python3

import os
import re
import glob
from collections import defaultdict
import argparse

def extract_metrics(log_file):
    """Extract runtime metrics from a log file."""
    metrics = {
        'gp_time': 0.0,
        'lg_time': 0.0,
        'dp_time': 0.0,
        'total_time': 0.0
    }
    
    try:
        with open(log_file, 'r') as f:
            lines = f.readlines()
            # Get the last few lines where metrics are reported
            for line in lines[-5:]:  # Look at last 5 lines to be safe
                # Extract runtime metrics
                runtime_match = re.search(r'GP Time: ([\d.]+) LG Time: ([\d.]+) DP Time: ([\d.]+) Total Place Time: ([\d.]+)', line)
                if runtime_match:
                    metrics['gp_time'] = float(runtime_match.group(1))
                    metrics['lg_time'] = float(runtime_match.group(2))
                    metrics['dp_time'] = float(runtime_match.group(3))
                    metrics['total_time'] = float(runtime_match.group(4))
    except Exception as e:
        print(f"Warning: Error processing {log_file}: {str(e)}")
    
    return metrics

def get_design_name(log_file):
    """Extract design name from the log file path."""
    # The directory format is: YYYY-MM-DD-HH:MM:SS_superblueN
    dir_name = os.path.basename(os.path.dirname(os.path.dirname(log_file)))
    match = re.search(r'_([^_]+)$', dir_name)
    if match:
        return match.group(1)
    return None

def compare_versions(version1_dir, version2_dir):
    """Compare metrics between two versions."""
    v1_results = defaultdict(dict)
    v2_results = defaultdict(dict)
    
    # Process version 1
    for log_file in glob.glob(os.path.join(version1_dir, "*/log/test.log")):
        design = get_design_name(log_file)
        if design:
            metrics = extract_metrics(log_file)
            v1_results[design] = metrics
    
    # Process version 2
    for log_file in glob.glob(os.path.join(version2_dir, "*/log/test.log")):
        design = get_design_name(log_file)
        if design:
            metrics = extract_metrics(log_file)
            v2_results[design] = metrics
    
    # Print comparison
    print("\nRuntime Comparison (Version 2 - Version 1)")
    print("-" * 70)
    header = (
        f"{'Design':<12} "
        f"{'GP Time %':>10} {'LG Time':>10} "
        f"{'DP Time':>10} {'Total %':>10}"
    )
    print(header)
    print("-" * 70)
    
    # Get all unique designs
    all_designs = sorted(set(list(v1_results.keys()) + list(v2_results.keys())))
    
    # Calculate averages
    total_diffs = {
        'lg_time': 0.0,
        'dp_time': 0.0
    }
    total_percentages = {
        'gp_time': 0.0,
        'total_time': 0.0
    }
    num_designs = 0
    
    for design in all_designs:
        if design in v1_results and design in v2_results:
            v1 = v1_results[design]
            v2 = v2_results[design]
            
            # Calculate differences for absolute values
            diffs = {
                'lg_time': v2['lg_time'] - v1['lg_time'],
                'dp_time': v2['dp_time'] - v1['dp_time']
            }
            
            # Calculate percentages for GP and Total time
            gp_pct = ((v2['gp_time'] - v1['gp_time']) / v1['gp_time'] * 100) if v1['gp_time'] != 0 else 0
            total_pct = ((v2['total_time'] - v1['total_time']) / v1['total_time'] * 100) if v1['total_time'] != 0 else 0
            
            # Update totals for average calculation
            for metric in total_diffs:
                total_diffs[metric] += diffs.get(metric, 0)
            total_percentages['gp_time'] += gp_pct
            total_percentages['total_time'] += total_pct
            num_designs += 1
            
            print(
                f"{design:<12} "
                f"{gp_pct:>10.2f} {diffs['lg_time']:>10.2f} "
                f"{diffs['dp_time']:>10.2f} {total_pct:>10.2f}"
            )
        else:
            print(f"{design:<12} {'N/A':>10} {'N/A':>10} {'N/A':>10} {'N/A':>10}")
    
    # Print averages if we have any valid comparisons
    if num_designs > 0:
        print("-" * 70)
        print(
            f"{'Average':<12} "
            f"{total_percentages['gp_time']/num_designs:>10.2f} {total_diffs['lg_time']/num_designs:>10.2f} "
            f"{total_diffs['dp_time']/num_designs:>10.2f} {total_percentages['total_time']/num_designs:>10.2f}"
        )

def main():
    parser = argparse.ArgumentParser(description='Compare runtime metrics between two versions of result logs')
    parser.add_argument('version1_dir', help='Path to the first version result directory')
    parser.add_argument('version2_dir', help='Path to the second version result directory')
    
    args = parser.parse_args()
    
    compare_versions(args.version1_dir, args.version2_dir)

if __name__ == '__main__':
    main()
