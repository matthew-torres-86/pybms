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
        networks: Optional[list[int]] = None,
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
        self._discovery_lock = None

    async def start(self) -> None:
        """Start BACnet manager and connect to network."""
        settings = get_settings()
        
        # Initialize discovery lock
        self._discovery_lock = asyncio.Lock()

        if self.use_mock or settings.bacnet_mock:
            logger.info("BACnet mock mode enabled")
            self._mock = MockBACnetManager()
            await self._mock.start()
            self._initialized = True
            return

        try:
            import BAC0
            
            logger.info(f"Starting BACnet on {settings.bacnet_ip}")
            
            # Parse IP address (remove /24 subnet mask if present)
            ip = settings.bacnet_ip.split('/')[0] if '/' in settings.bacnet_ip else settings.bacnet_ip
            
            # Initialize BAC0 synchronously before entering async context
            self._bacnet = BAC0.connect(
                ip=ip,
                deviceId=settings.bacnet_device_id,
            )
            logger.info("BACnet started successfully")
            self._initialized = True

        except Exception as e:
            logger.error(f"Failed to start BACnet: {e}")
            logger.warning("Falling back to mock BACnet mode")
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
            # Disconnect synchronously
            if hasattr(self._bacnet, 'disconnect'):
                self._bacnet.disconnect()
            elif hasattr(self._bacnet, 'close'):
                self._bacnet.close()
            logger.info("BACnet stopped successfully")

        except Exception as e:
            logger.error(f"Error stopping BACnet: {e}")
        finally:
            self._bacnet = None
            self._initialized = False

    @property
    def is_connected(self) -> bool:
        """Check if BACnet is connected."""
        return self._initialized and self._bacnet is not None

    async def discover_devices(self, global_broadcast: bool = True) -> list[DeviceInfo]:
        """Discover BACnet devices on network."""
        if not self._initialized:
            raise RuntimeError("BACnet not initialized")

        if self._mock:
            return await self._mock.discover_devices(global_broadcast)

        if not self._discovery_lock:
            self._discovery_lock = asyncio.Lock()

        async with self._discovery_lock:
            try:
                logger.info(f"Starting discovery with global_broadcast={global_broadcast}")
                
                # Call BAC0's discover method synchronously (it returns None, fire-and-forget)
                # limits=(0, 4194303) covers all BACnet device IDs
                self._bacnet.discover(
                    limits=(0, 4194303),
                    global_broadcast=global_broadcast,
                )
                
                # Give it time to collect responses from devices on network
                await asyncio.sleep(10)  # 10 seconds for device responses

                # Extract device info from BAC0's internal device cache
                devices = await self._extract_devices()

                self.last_discovery = datetime.utcnow()
                self.devices = {d.address: d for d in devices}
                logger.info(f"Discovered {len(devices)} devices")
                return devices

            except Exception as e:
                logger.error(f"Discovery failed: {e}")
                raise

    async def discover_devices_in_range(
        self,
        device_id_low: int,
        device_id_high: int,
        networks: Optional[list[int]] = None,
    ) -> list[DeviceInfo]:
        """Discover devices in a specific device ID range.
        
        Uses BAC0's discover(networks=..., limits=(low, high)) to search only
        within the specified networks and device ID range.
        
        Args:
            device_id_low: Minimum device ID to search for
            device_id_high: Maximum device ID to search for
            networks: Optional list of specific network numbers to search.
                     If None, searches all known networks (unicast only).
        """
        if not self._initialized:
            raise RuntimeError("BACnet not initialized")

        if self._mock:
            return await self._mock.discover_devices_in_range(
                device_id_low, device_id_high, networks
            )

        if not self._discovery_lock:
            self._discovery_lock = asyncio.Lock()

        async with self._discovery_lock:
            try:
                # Build discovery parameters
                discover_kwargs = {
                    "limits": (device_id_low, device_id_high),
                    "global_broadcast": False,  # Only unicast to known networks
                }
                
                # Add networks parameter if specified
                if networks:
                    discover_kwargs["networks"] = networks
                    logger.info(f"Discovering on networks {networks} in range {device_id_low}-{device_id_high}")
                else:
                    logger.info(f"Discovering on all known networks in range {device_id_low}-{device_id_high}")
                
                # BAC0 discover is fire-and-forget (returns None), not awaitable
                self._bacnet.discover(**discover_kwargs)
                
                # Give it time to collect responses from devices in range
                await asyncio.sleep(10)  # 10 seconds for device responses

                # Extract device info from BAC0's internal device cache
                devices = await self._extract_devices_in_range(device_id_low, device_id_high)

                self.last_discovery = datetime.utcnow()
                self.devices = {d.address: d for d in devices}
                logger.info(f"Discovered {len(devices)} devices in range {device_id_low}-{device_id_high}")
                return devices

            except Exception as e:
                logger.error(f"Range discovery failed: {e}")
                raise

    async def _extract_devices(self) -> list[DeviceInfo]:
        """Extract device information from BAC0's device cache.
        
        BAC0's devices property is async, so we await it.
        """
        devices = []
        try:
            # devices is now an async property that needs to be awaited
            bacnet_devices = await self._bacnet.devices
            
            if bacnet_devices:
                for addr, device in bacnet_devices.items():
                    try:
                        # Extract device ID 
                        dev_id = 0
                        if hasattr(device, 'deviceIdentifier'):
                            dev_id = device.deviceIdentifier[1]
                        elif hasattr(device, 'device_id'):
                            dev_id = device.device_id
                        
                        devices.append(
                            DeviceInfo(
                                address=str(addr),
                                device_id=dev_id,
                                name=getattr(device, 'deviceName', None),
                                vendor=getattr(device, 'vendorName', None),
                                model=getattr(device, 'modelName', None),
                                is_online=True,
                                last_seen=datetime.utcnow(),
                            )
                        )
                    except Exception as e:
                        logger.warning(f"Error extracting device info: {e}")
        except Exception as e:
            logger.error(f"Error processing discovered devices: {e}")
        
        return devices

    async def _extract_devices_in_range(
        self, device_id_low: int, device_id_high: int
    ) -> list[DeviceInfo]:
        """Extract device information filtered by ID range.
        
        BAC0's devices property is async, so we await it.
        """
        devices = []
        try:
            # devices is now an async property that needs to be awaited
            bacnet_devices = await self._bacnet.devices
            
            if bacnet_devices:
                for addr, device in bacnet_devices.items():
                    try:
                        # Extract device ID 
                        dev_id = 0
                        if hasattr(device, 'deviceIdentifier'):
                            dev_id = device.deviceIdentifier[1]
                        elif hasattr(device, 'device_id'):
                            dev_id = device.device_id
                        
                        # Double-check device ID is in range
                        if device_id_low <= dev_id <= device_id_high:
                            devices.append(
                                DeviceInfo(
                                    address=str(addr),
                                    device_id=dev_id,
                                    name=getattr(device, 'deviceName', None),
                                    vendor=getattr(device, 'vendorName', None),
                                    model=getattr(device, 'modelName', None),
                                    is_online=True,
                                    last_seen=datetime.utcnow(),
                                )
                            )
                    except Exception as e:
                        logger.warning(f"Error extracting device info: {e}")
        except Exception as e:
            logger.error(f"Error processing discovered devices: {e}")
        
        return devices

    async def read_point(
        self,
        address: str,
        obj_type: str,
        instance: int,
        prop: str = "presentValue",
    ) -> Optional[float | bool | str]:
        """Read a BACnet point value."""
        if not self._initialized:
            raise RuntimeError("BACnet not initialized")

        if self._mock:
            return await self._mock.read_point(address, obj_type, instance, prop)

        try:
            loop = asyncio.get_event_loop()
            
            def _do_read():
                try:
                    # BAC0 read syntax: "address objectType instance propertyName"
                    point_ref = f"{address} {obj_type} {instance} {prop}"
                    return self._bacnet.read(point_ref)
                except Exception as e:
                    logger.error(f"Read failed: {e}")
                    return None
            
            value = await loop.run_in_executor(None, _do_read)
            return value

        except Exception as e:
            logger.error(f"Read failed for {address}: {e}")
            raise

    async def write_point(
        self,
        address: str,
        obj_type: str,
        instance: int,
        value: float | bool | str,
        priority: int = 10,
    ) -> bool:
        """Write to a BACnet point."""
        if not self._initialized:
            raise RuntimeError("BACnet not initialized")

        if self._mock:
            return await self._mock.write_point(address, obj_type, instance, value, priority)

        try:
            loop = asyncio.get_event_loop()
            
            def _do_write():
                try:
                    # BAC0 write syntax
                    point_ref = f"{address} {obj_type} {instance} presentValue"
                    self._bacnet.write(point_ref, value, priority=priority)
                    return True
                except Exception as e:
                    logger.error(f"Write failed: {e}")
                    return False
            
            result = await loop.run_in_executor(None, _do_write)
            return result

        except Exception as e:
            logger.error(f"Write failed for {address}: {e}")
            return False


__all__ = ["BACnetManager", "MockBACnetManager"]
