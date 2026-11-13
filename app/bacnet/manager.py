"""
BACnet manager: connection, device discovery, operations.
"""

import asyncio
from datetime import datetime
from typing import Optional

from app.bacnet.models import DeviceInfo, PointInfo
from app.settings import get_settings
from config import get_logger

logger = get_logger(__name__)


class MockBACnetManager:
    """Mock BACnet manager for development/testing without real network."""

    def __init__(self):
        self._initialized = False
        self.devices = {}
        self.points = {}
        self.last_discovery = None

    async def start(self) -> None:
        """Start the mock BACnet manager."""
        logger.info("Mock BACnet manager started")
        self._initialized = True

    async def stop(self) -> None:
        """Stop the mock BACnet manager."""
        logger.info("Mock BACnet manager stopped")
        self._initialized = False

    @property
    def is_connected(self) -> bool:
        """Check if BACnet is connected."""
        return self._initialized

    async def discover_devices(self, global_broadcast: bool = True) -> list[DeviceInfo]:
        """Discover BACnet devices (mock returns empty list)."""
        self.last_discovery = datetime.utcnow()
        return []

    async def discover_devices_in_range(
        self,
        device_id_low: int,
        device_id_high: int,
    ) -> list[DeviceInfo]:
        """Discover devices in a specific device ID range (mock returns empty list)."""
        self.last_discovery = datetime.utcnow()
        logger.info(f"Mock discovery in range {device_id_low}-{device_id_high}")
        return []

    async def read_point(
        self,
        address: str,
        obj_type: str,
        instance: int,
        prop: str = "presentValue",
    ) -> Optional[float | bool | str]:
        """Read a BACnet point value (mock returns None)."""
        return None

    async def write_point(
        self,
        address: str,
        obj_type: str,
        instance: int,
        value: float | bool | str,
        priority: int = 10,
    ) -> bool:
        """Write to a BACnet point (mock always succeeds)."""
        return True


class BACnetManager:
    """Real BACnet manager using BAC0 library."""

    def __init__(self, use_mock: bool = False):
        self._bacnet = None
        self._mock = None
        self._initialized = False
        self.use_mock = use_mock
        self.devices = {}
        self.points = {}
        self.last_discovery = None
        self._discovery_lock = asyncio.Lock()

    async def start(self) -> None:
        """Start BACnet manager and connect to network."""
        settings = get_settings()

        if self.use_mock or settings.bacnet_mock:
            logger.info("BACnet mock mode enabled")
            self._mock = MockBACnetManager()
            await self._mock.start()
            self._initialized = True
            return

        try:
            import BAC0

            logger.info(f"Starting BACnet on {settings.bacnet_ip}")
            loop = asyncio.get_event_loop()
            self._bacnet = await loop.run_in_executor(
                None,
                lambda: BAC0.start(
                    ip=settings.bacnet_ip,
                    deviceId=settings.bacnet_device_id,
                ),
            )
            logger.info("BACnet started successfully")
            self._initialized = True

        except Exception as e:
            logger.error(f"Failed to start BACnet: {e}")
            # Fall back to mock mode
            self._mock = MockBACnetManager()
            await self._mock.start()
            self._initialized = True

    async def stop(self) -> None:
        """Stop BACnet manager."""
        if self._mock:
            await self._mock.stop()
            self._initialized = False
            return

        if not self._bacnet:
            logger.info("BACnet not running")
            return

        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, lambda: BAC0.stop(self._bacnet))
            logger.info("BACnet stopped successfully")
        except Exception as e:
            logger.error(f"Error stopping BACnet: {e}")
        finally:
            self._bacnet = None
            self._initialized = False

    @property
    def is_connected(self) -> bool:
        """Check if BACnet is connected."""
        return self._initialized

    async def discover_devices(self, global_broadcast: bool = True) -> list[DeviceInfo]:
        """Discover BACnet devices on network."""
        if not self._initialized:
            raise RuntimeError("BACnet not initialized")

        if self._mock:
            return await self._mock.discover_devices(global_broadcast)

        async with self._discovery_lock:
            try:
                loop = asyncio.get_event_loop()
                # Run blocking discovery in executor
                await loop.run_in_executor(
                    None,
                    lambda: self._bacnet._discover(global_broadcast=global_broadcast),
                )

                # Extract device info
                devices = []
                for addr, device in self._bacnet.devices.items():
                    try:
                        devices.append(
                            DeviceInfo(
                                address=str(addr),
                                device_id=device.device_id,
                                name=getattr(device, "name", None),
                                vendor=getattr(device, "vendor_name", None),
                                model=getattr(device, "model_name", None),
                                is_online=True,
                                last_seen=datetime.utcnow(),
                            )
                        )
                    except Exception as e:
                        logger.warning(f"Error processing device {addr}: {e}")

                self.last_discovery = datetime.utcnow()
                self.devices = {d.address: d for d in devices}
                logger.info(f"Discovered {len(devices)} devices via global broadcast")
                return devices

            except Exception as e:
                logger.error(f"Global broadcast discovery failed: {e}")
                return []

    async def discover_devices_in_range(
        self,
        device_id_low: int,
        device_id_high: int,
    ) -> list[DeviceInfo]:
        """
        Discover BACnet devices in a specific device ID range.
        
        This is useful for targeted discovery when you know the approximate
        device ID range (e.g., VAV units 1000-2000).
        
        Parameters:
        - device_id_low: Lowest device ID to target (0-4194303)
        - device_id_high: Highest device ID to target (0-4194303)
        
        Returns:
        - List of discovered devices in the specified range
        """
        if not self._initialized:
            raise RuntimeError("BACnet not initialized")

        if self._mock:
            return await self._mock.discover_devices_in_range(device_id_low, device_id_high)

        async with self._discovery_lock:
            try:
                loop = asyncio.get_event_loop()
                
                # Send WHO-IS requests for each device ID in range
                logger.info(f"Starting discovery for device ID range {device_id_low}-{device_id_high}")
                
                # Run the discovery in executor
                def discover_range():
                    discovered = []
                    # Query each device ID sequentially
                    for device_id in range(device_id_low, device_id_high + 1):
                        try:
                            # WHO-IS request for specific device
                            # This uses BACnet's standard discovery mechanism
                            self._bacnet._whois(low_limit=device_id, high_limit=device_id)
                        except Exception as e:
                            logger.debug(f"Query device {device_id}: {e}")
                    
                    # Return currently discovered devices in the range
                    return self._bacnet.devices
                
                discovered_raw = await loop.run_in_executor(None, discover_range)

                # Extract device info for devices in range
                devices = []
                for addr, device in discovered_raw.items():
                    try:
                        device_id = device.device_id
                        if device_id_low <= device_id <= device_id_high:
                            devices.append(
                                DeviceInfo(
                                    address=str(addr),
                                    device_id=device_id,
                                    name=getattr(device, "name", None),
                                    vendor=getattr(device, "vendor_name", None),
                                    model=getattr(device, "model_name", None),
                                    is_online=True,
                                    last_seen=datetime.utcnow(),
                                )
                            )
                    except Exception as e:
                        logger.warning(f"Error processing device {addr}: {e}")

                self.last_discovery = datetime.utcnow()
                # Update devices cache with discovered ones in range
                for d in devices:
                    self.devices[d.address] = d
                    
                logger.info(f"Discovered {len(devices)} devices in range {device_id_low}-{device_id_high}")
                return devices

            except Exception as e:
                logger.error(f"Range discovery failed: {e}")
                return []

    async def read_point(
        self,
        address: str,
        obj_type: str,
        instance: int,
        prop: str = "presentValue",
    ) -> Optional[float | bool | str]:
        """Read a single BACnet point."""
        if not self._initialized:
            raise RuntimeError("BACnet not initialized")

        if self._mock:
            return await self._mock.read_point(address, obj_type, instance, prop)

        try:
            loop = asyncio.get_event_loop()
            value = await loop.run_in_executor(
                None,
                lambda: self._bacnet.read(
                    f"{address} {obj_type} {instance} {prop}"
                ),
            )
            logger.debug(f"Read {address}:{obj_type}:{instance} = {value}")
            return value

        except Exception as e:
            logger.error(f"Read failed for {address}:{obj_type}:{instance}: {e}")
            return None

    async def write_point(
        self,
        address: str,
        obj_type: str,
        instance: int,
        value: float | bool | str,
        priority: int = 10,
    ) -> bool:
        """Write to a BACnet point with priority."""
        if not self._initialized:
            raise RuntimeError("BACnet not initialized")

        if self._mock:
            return await self._mock.write_point(address, obj_type, instance, value, priority)

        try:
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None,
                lambda: self._bacnet._write(
                    f"{address} {obj_type} {instance} presentValue {value} - {priority}"
                ),
            )
            success = result is not None
            logger.info(
                f"Write {address}:{obj_type}:{instance} = {value} (priority {priority}): {'OK' if success else 'FAILED'}"
            )
            return success

        except Exception as e:
            logger.error(f"Write failed for {address}:{obj_type}:{instance}: {e}")
            return False

    async def read_points_bulk(
        self,
        specs: list[tuple[str, str, int]],
    ) -> list[Optional[float | bool | str]]:
        """Read multiple points efficiently."""
        tasks = [
            self.read_point(address, obj_type, instance)
            for address, obj_type, instance in specs
        ]
        return await asyncio.gather(*tasks)
