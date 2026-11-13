"""Mock data simulator for testing real-time graphics without real BACnet devices."""

import asyncio
import random
from datetime import datetime
from typing import Dict, Optional

from sqlalchemy import select
from app.db.models import BACnetPoint
from app.db.engine import AsyncSessionLocal
from app.websocket import ws_manager
from config import get_logger

logger = get_logger(__name__)


class DataSimulator:
    """Simulates realistic BACnet point values."""
    
    # Point value ranges for different types
    POINT_DEFAULTS = {
        "Supply Air Temp": {"min": 55, "max": 75, "base": 65},
        "Return Air Temp": {"min": 68, "max": 78, "base": 72},
        "Setpoint Temp": {"min": 70, "max": 74, "base": 72},
        "Damper Position": {"min": 0, "max": 100, "base": 50},
        "Fan Status": {"values": [0, 1], "base": 1},
        "Filter Alarm": {"values": [0, 1], "base": 0},
        
        "Zone A Brightness": {"min": 0, "max": 100, "base": 75},
        "Zone B Brightness": {"min": 0, "max": 100, "base": 75},
        "Occupancy Zone A": {"values": [0, 1], "base": 1},
        "Occupancy Zone B": {"values": [0, 1], "base": 0},
        "Daylight Level": {"min": 0, "max": 1000, "base": 500},
        
        "Total Power": {"min": 10, "max": 500, "base": 250},
        "Phase A Current": {"min": 10, "max": 100, "base": 50},
        "Phase B Current": {"min": 10, "max": 100, "base": 50},
        "Phase C Current": {"min": 10, "max": 100, "base": 50},
        "Power Factor": {"min": 0.85, "max": 0.99, "base": 0.95},
        "Voltage AB": {"min": 200, "max": 250, "base": 230},
        
        "Chilled Water Supply Temp": {"min": 42, "max": 48, "base": 45},
        "Chilled Water Return Temp": {"min": 54, "max": 60, "base": 57},
        "Condenser Water Supply Temp": {"min": 75, "max": 90, "base": 82},
        "Condenser Water Return Temp": {"min": 85, "max": 100, "base": 92},
        "Chiller Load": {"min": 20, "max": 100, "base": 60},
        "Chiller Status": {"values": [0, 1], "base": 1},
        "Chiller Fault": {"values": [0, 1], "base": 0},
        
        "Hot Water Supply Temp": {"min": 130, "max": 160, "base": 145},
        "Hot Water Return Temp": {"min": 100, "max": 130, "base": 115},
        "Boiler Setpoint": {"min": 140, "max": 160, "base": 150},
        "Boiler Load": {"min": 0, "max": 100, "base": 30},
        "Boiler Status": {"values": [0, 1], "base": 1},
        "Gas Flow": {"min": 0, "max": 500, "base": 100},
        
        "System Status": {"values": [0, 1], "base": 0},
        "Database Size": {"min": 100, "max": 500, "base": 250},
        "CPU Load": {"min": 5, "max": 80, "base": 30},
        "Memory Usage": {"min": 30, "max": 70, "base": 50},
        "Connected Devices": {"min": 50, "max": 100, "base": 80},
    }
    
    def __init__(self):
        self.current_values: Dict[str, float | bool] = {}
        self.running = False
    
    def get_simulated_value(self, point_name: str) -> float | bool:
        """Get a simulated value for a point with realistic variance."""
        config = self.POINT_DEFAULTS.get(point_name, {"min": 0, "max": 100, "base": 50})
        
        # Binary values
        if "values" in config:
            # Add some randomness but stay mostly at base value
            if random.random() > 0.02:  # 98% chance to stay at base
                return bool(config["base"])
            return random.choice(config["values"]) == 1
        
        # Analog values with gradual change
        base = config["base"]
        min_val = config["min"]
        max_val = config["max"]
        
        # Get current value or initialize
        current = self.current_values.get(point_name, base)
        
        # Small random walk
        change = random.gauss(0, 0.5)
        new_value = current + change
        
        # Keep within bounds
        new_value = max(min_val, min(max_val, new_value))
        
        # Store for next iteration
        self.current_values[point_name] = new_value
        
        # Round to 1 decimal
        return round(new_value, 1)
    
    async def start_simulation(self):
        """Start the data simulator loop."""
        self.running = True
        logger.info("Data simulator started")
        
        async with AsyncSessionLocal() as db:
            # Load all points from database
            result = await db.execute(select(BACnetPoint))
            points = result.scalars().all()
            
            if not points:
                logger.warning("No BACnet points found in database")
                return
            
            logger.info(f"Simulator loaded {len(points)} points")
            
            # Keep reference to points outside the loop
            point_list = points
        
        # Simulation loop
        iteration = 0
        while self.running:
            try:
                # Generate and broadcast updates
                for point in point_list:
                    # Skip based on probability to avoid overwhelming WebSocket
                    if random.random() > 0.3:  # 30% of points update per cycle
                        continue
                    
                    value = self.get_simulated_value(point.name or f"Point {point.id}")
                    
                    # Broadcast to all graphics subscribed to this point
                    await ws_manager.broadcast_point_update(
                        graphic_id=0,  # Broadcast to all graphics
                        point_id=point.point_id,
                        value=value,
                    )
                
                iteration += 1
                if iteration % 10 == 0:
                    logger.debug(f"Simulator broadcast cycle {iteration}")
                
                # Update every 2 seconds
                await asyncio.sleep(2)
            
            except Exception as e:
                logger.error(f"Error in simulation loop: {e}")
                await asyncio.sleep(2)
    
    async def stop_simulation(self):
        """Stop the data simulator."""
        self.running = False
        logger.info("Data simulator stopped")


# Global simulator instance
data_simulator = DataSimulator()


__all__ = ["DataSimulator", "data_simulator"]
