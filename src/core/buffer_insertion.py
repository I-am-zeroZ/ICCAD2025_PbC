import logging
from typing import List, Tuple, Dict, Optional
from src.initializer import get_init_density_map
import torch
from src.database import *
from utils import *
class BufferInsertion:
    """
    Buffer insertion engine that adds buffers to critical paths.
    """
    
    def __init__(self, rawdb, gpdb, data, gputimer=None):
        """
        Initialize buffer insertion engine.
        
        Args:
            rawdb: Raw database containing netlist information
            gpdb: Global placement database (optional)
            gputimer: GPU timer for timing analysis (optional)
        """
        self.rawdb = rawdb
        self.gpdb = gpdb
        self.gputimer = gputimer
        self.logger = logging.getLogger(__name__)
        self.buffer_count = 0
        self.data = data
        
    def insert_buffer(self, net_name: str, buffer_type: str, sink_pins: List[str], 
                     buffer_x: float, buffer_y: float) -> bool:
        """
        Insert a buffer on the specified net for the given sink pins.
        
        Args:
            net_name: Name of the net to buffer
            buffer_type: Cell type name for the buffer (e.g. "BUF_X1")
            sink_pins: List of sink pin names to connect to buffer output
            buffer_x: X coordinate for buffer placement
            buffer_y: Y coordinate for buffer placement
            
        Returns:
            True if buffer insertion was successful
        """
        # Generate unique buffer name
        buffer_name = f"BUF_{net_name}_{self.buffer_count}"
        
        # Call the C++ buffer insertion API
        result = self.rawdb.insertBuffer(
            buffer_name = buffer_name,
            buffer_type = buffer_type,
            net_name = net_name,
            sink_pin_names = sink_pins,
            buffer_x = int(buffer_x),
            buffer_y = int(buffer_y)
        )

        if result:
            self.buffer_count += 1
            self.logger.info(f"Inserted buffer {buffer_name} on net {net_name}")
            return True
        return False
    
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
        
        return self.data  # Return the new data object
    
    def test_buffering(self):
        # randomly pick a net
        # net_name = random.choice(self.gpdb.net_names())
        # buffer_type = "BUFx12_ASAP7_75t_R"
        # sink_pins = random.sample(self.rawdb.get_sink_pin_names(net_name), 2)
        # # random;y pick a position within the die
        # dieLX, dieHX, dieLY, dieHY = self.gpdb.dieInfo()
        # buffer_x = random.uniform(dieLX, dieHX)
        # buffer_y = random.uniform(dieLY, dieHY)

        # # Insert buffer
        # success = self.insert_buffer(net_name, buffer_type, sink_pins, buffer_x, buffer_y)
        success = self.rawdb.test_buffering()
        assert success, "Buffer insertion failed"