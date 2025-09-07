"""
Gate Sizing API for Global Placement Flow

This module provides power-based gate sizing functionality that integrates
with the global placement flow and timing optimization.
"""

import logging
from typing import List, Optional, Dict, Tuple
from src.database import PlaceData
from src.initializer import get_init_density_map
import torch


class GateSizer:
    """
    Gate sizing engine that optimizes cell sizes based on power consumption
    and integrates with timing analysis.
    
    Example usage:
        gate_sizer = GateSizer(rawdb, gpdb, gputimer)
        
        # Get current cell type
        current_type = gate_sizer.get_cell_type("cell_123")
        
        # Change cell size
        if gate_sizer.increase_cell_size("cell_123"):
            new_type = gate_sizer.get_cell_type("cell_123")
            gate_sizer.commit_timing_updates()
    """
    
    def __init__(self, rawdb, gpdb, data, gputimer=None):
        """
        Initialize the gate sizer.
        
        Args:
            rawdb: Raw database containing cell and library information
            gpdb: Global placement database
            gputimer: GPU timer for timing analysis (optional)
        """
        self.rawdb = rawdb
        self.gpdb = gpdb
        self.gputimer = gputimer
        self.logger = logging.getLogger(__name__)
        self.data = data
        
        # Check if liberty library is loaded through the Database::load() method
        # The cell database should be loaded via rawdb.load() which calls CellLib::read()
        # if not hasattr(rawdb, 'liberty_read') or not rawdb.liberty_read:
        #     raise ValueError("Liberty library not loaded. Call rawdb.load() to read cell database through Database::load() method.")
    
    # def write_cell_type_changes(self, filename: str):
    #     self.rawdb.write_cell_type_changes(filename)
    
    def refresh_gpdb_data(self, args, logger, device):
        # reset gpdb
        self.gpdb.reset()
        logger.info("GPDB reset completed")
        # self.gpdb.setup()
        self.gpdb.update()
        logger.info("GPDB setup completed")
        
        # Create new data...
        new_design_info = self.data.update_design_info(self.gpdb)
        
        # Free old data memory
        del self.data
        torch.cuda.empty_cache()
        
        self.data = PlaceData(args, logger, **new_design_info)
        self.data = self.data.to(device)
        self.data = self.data.preprocess()
        
        # Regenerate dependent structures
        get_init_density_map(self.rawdb, self.gpdb, self.data, args, logger)
        self.data.init_filler()

        self.data.ori_node_pos = self.data.node_pos.clone()
        return self.data  # Return the new data object
    
    def write_eco_commands(self, filename : str):
        self.rawdb.write_eco_commands(filename)
        
    def change_cell_type_by_power(self, cell_name: str, target_power: float) -> bool:
        """
        Change a cell to the best matching size based on target power.
        
        Args:
            cell_name: Name of the cell to change
            target_power: Target power consumption
            
        Returns:
            True if successful, False otherwise
        """
        if not self.rawdb.change_cell_type_by_power(cell_name, target_power):
            return False
        
        # Update timing_arc_id_map if gputimer is available
        if self.gputimer is not None:
            # The timing_arc_id_map will be updated automatically by the C++ backend
            pass
        
        return True
    
    def get_available_cell_sizes(self, cell_name: str) -> List[str]:
        """
        Get all available sizes for a given cell.
        
        Args:
            cell_name: Name of the cell
            
        Returns:
            List of available cell type names
        """
        return self.rawdb.get_available_cell_sizes(cell_name)
    
    def get_cell_power(self, cell_type_name: str) -> float:
        """
        Get the power consumption of a cell type.
        
        Args:
            cell_type_name: Name of the cell type
            
        Returns:
            Power consumption, or -1.0 if not found
        """
        return self.rawdb.get_cell_power(cell_type_name)
    
    def get_best_cell_size_by_power(self, cell_name: str, target_power: float) -> str:
        """
        Find the best cell size that matches the target power.
        
        Args:
            cell_name: Name of the cell
            target_power: Target power consumption
            
        Returns:
            Best matching cell type name, or empty string if not found
        """
        return self.rawdb.get_best_cell_size_by_power(cell_name, target_power)
    
    def get_cell_type(self, cell_name: str) -> str:
        """
        Get the current cell type name for a given cell.
        
        Args:
            cell_name: Name of the cell
            
        Returns:
            Current cell type name, or empty string if not found
        """
        return self.rawdb.get_cell_type_name(cell_name)
    
    def reset_cell_type_change(self, cell_name: str) -> bool:
        """
        Reset the cell type change for a given cell.
        """
        return self.rawdb.reset_cell_type_change(cell_name)
        
    def increase_cell_size(self, cell_name: str) -> bool:
        """
        Increase the cell size by one step (next higher power consumption).
        Note: This only updates CPU data. Call commit_timing_updates() to sync to GPU.
        
        Args:
            cell_name: Name of the cell to upsize
            
        Returns:
            True if successful, False if already at maximum size or error
        """
        current_cell_type = self.get_cell_type(cell_name)
        new_cell_type = self.rawdb.increase_cell_size(cell_name)
        if self.gputimer is not None and current_cell_type != new_cell_type and new_cell_type != "":
            self.gputimer.update_timing_luts_for_cell_change(cell_name, current_cell_type, new_cell_type)
            return True
        return False
    
    def decrease_cell_size(self, cell_name: str) -> bool:
        """
        Decrease the cell size by one step (next lower power consumption).
        Note: This only updates CPU data. Call commit_timing_updates() to sync to GPU.
        
        Args:
            cell_name: Name of the cell to downsize
            
        Returns:
            True if successful, False if already at minimum size or error
        """
        current_cell_type = self.get_cell_type(cell_name)
        new_cell_type = self.rawdb.decrease_cell_size(cell_name)
        if self.gputimer is not None and current_cell_type != new_cell_type and new_cell_type != "":
            self.gputimer.update_timing_luts_for_cell_change(cell_name, current_cell_type, new_cell_type)
            return True
        return False
    
    def commit_timing_updates(self) -> bool:
        """
        Commit all pending timing updates from CPU to GPU.
        
        Returns:
            True if gputimer is available and commit successful, False otherwise
        """
        if self.gputimer is not None:
            self.gputimer.commit_update_cell_timing_data()
            self.logger.info("Committed timing updates to GPU")
            return True
        else:
            self.logger.warning("No gputimer available - no timing updates to commit")
            return False
            
    
    def adaptive_sizing_by_slack(self, cell_slack_pairs: List[Tuple[str, float]], 
                                slack_increase_threshold: float = 0.0,
                                slack_decrease_threshold: float = 1e3,
                                auto_commit: bool = False) -> Dict[str, str]:
        """
        Adaptively size cells based on their timing slack.
        Note: Call commit_timing_updates() after this method to sync to GPU.
        
        Args:
            cell_slack_pairs: List of (cell_name, slack) tuples
            slack_threshold: Slack threshold - positive means timing is good, negative means violation
            auto_commit: If True, automatically commit timing updates to GPU
            
        Returns:
            Dictionary mapping cell names to their final cell types
        """
        result = {}
        
        # Sort by slack - most critical (most negative) first
        sorted_cells = sorted(cell_slack_pairs, key=lambda x: x[1])
        
        for cell_name, slack in sorted_cells:
            if slack < slack_increase_threshold:
                # Timing violation - try to upsize
                # get fanout degree of the cell
                success = False
                success = self.increase_cell_size(cell_name)
                if success:
                    result[cell_name] = "upsized"
                    self.logger.info(f"Upsized critical cell {cell_name} (slack: {slack:.3f})")
            elif slack > slack_decrease_threshold:
                # Good timing - try to downsize to save power
                success = self.decrease_cell_size(cell_name)
                if success:
                    result[cell_name] = "downsized"
                    self.logger.info(f"Downsized non-critical cell {cell_name} (slack: {slack:.3f})")
        
        # Optionally commit timing updates to GPU
        if auto_commit and result:
            self.commit_timing_updates()
        
        self.logger.info(f"Adaptive sizing completed: {len(result)} cells changed")
        return result
    

def integrate_gate_sizing_with_gp(args, logger, data, rawdb, gpdb, gputimer=None):
    """
    Integrate gate sizing with the global placement flow.
    
    This function can be called during GP iterations to perform
    power-based gate sizing optimization.
    """
    if not args.enable_gate_sizing:
        return
    
    logger.info("Starting gate sizing optimization...")
    
    gate_sizer = GateSizer(rawdb, gpdb, gputimer)
    
    # Example usage: size cells to meet a power budget
    if hasattr(args, 'power_budget') and args.power_budget > 0:
        # Get all movable cells
        movable_cells = []  # This would need to be populated from data
        
        # For each cell, try to change its type based on power target
        changes_made = 0
        for cell_name in movable_cells:
            if gate_sizer.change_cell_type_by_power(cell_name, args.power_budget / len(movable_cells)):
                changes_made += 1
        
        if changes_made > 0:
            gate_sizer.commit_timing_updates()
        logger.info(f"Gate sizing completed. Changed {changes_made} cells.")
    
    # Example usage: optimize timing critical paths
    if gputimer is not None and hasattr(args, 'optimize_critical_timing') and args.optimize_critical_timing:
        # Get critical cells from timing analysis
        critical_cells = []  # This would need to be extracted from timing analysis
        
        # For each critical cell, try to increase its size
        changes_made = 0
        for cell_name in critical_cells:
            if gate_sizer.increase_cell_size(cell_name):
                changes_made += 1
        
        if changes_made > 0:
            gate_sizer.commit_timing_updates()
        logger.info(f"Critical path optimization completed. Changed {changes_made} cells.")


# Example usage in GP flow integration
def add_gate_sizing_to_gp_args(parser):
    """Add gate sizing arguments to the GP argument parser."""
    parser.add_argument('--enable_gate_sizing', action='store_true',
                       help='Enable gate sizing during global placement')
    parser.add_argument('--power_budget', type=float, default=0.0,
                       help='Total power budget for gate sizing')
    parser.add_argument('--optimize_critical_timing', action='store_true',
                       help='Optimize timing critical paths by upsizing')
    parser.add_argument('--gate_sizing_frequency', type=int, default=10,
                       help='Frequency of gate sizing optimization (every N iterations)')