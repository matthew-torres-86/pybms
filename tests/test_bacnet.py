"""
BACnet layer tests.
"""

import pytest
from datetime import datetime

from app.bacnet import BACnetManager, COVManager
from app.bacnet.models import PointSpec, DeviceInfo


class TestBACnetManager:
    """BACnetManager tests."""

    @pytest.mark.asyncio
    async def test_manager_initialization(self):
        """Test BACnetManager initialization."""
        manager = BACnetManager(use_mock=True)
        assert not manager.is_connected

    @pytest.mark.asyncio
    async def test_manager_start_stop(self):
        """Test BACnetManager start/stop."""
        manager = BACnetManager(use_mock=True)
        
        await manager.start()
        assert manager.is_connected
        
        await manager.stop()
        assert not manager.is_connected

    @pytest.mark.asyncio
    async def test_discover_devices(self):
        """Test device discovery."""
        manager = BACnetManager(use_mock=True)
        await manager.start()
        
        devices = await manager.discover_devices()
        assert isinstance(devices, list)
        
        await manager.stop()

    @pytest.mark.asyncio
    async def test_read_point(self):
        """Test reading a point."""
        manager = BACnetManager(use_mock=True)
        await manager.start()
        
        value = await manager.read_point("192.168.1.10", "analogInput", 1)
        assert value is None  # Mock returns None
        
        await manager.stop()

    @pytest.mark.asyncio
    async def test_write_point(self):
        """Test writing to a point."""
        manager = BACnetManager(use_mock=True)
        await manager.start()
        
        success = await manager.write_point("192.168.1.10", "analogOutput", 1, 75.0)
        assert success is True  # Mock always succeeds
        
        await manager.stop()

    @pytest.mark.asyncio
    async def test_read_points_bulk(self):
        """Test bulk point reading."""
        manager = BACnetManager(use_mock=True)
        await manager.start()
        
        specs = [
            ("192.168.1.10", "analogInput", 1),
            ("192.168.1.10", "analogInput", 2),
            ("192.168.1.10", "binaryInput", 1),
        ]
        
        values = await manager.read_points_bulk(specs)
        assert len(values) == 3
        
        await manager.stop()


class TestCOVManager:
    """COVManager tests."""

    @pytest.mark.asyncio
    async def test_cov_subscription(self):
        """Test COV subscription."""
        cov = COVManager()
        
        cov.subscribe("192.168.1.10:analogInput:1")
        assert cov.subscription_count == 1
        
        cov.subscribe("192.168.1.10:analogInput:2")
        assert cov.subscription_count == 2
        
        cov.unsubscribe("192.168.1.10:analogInput:1")
        assert cov.subscription_count == 1

    @pytest.mark.asyncio
    async def test_cov_dispatch(self):
        """Test COV update dispatch."""
        cov = COVManager()
        
        # Dispatch an update
        await cov.dispatch_update("192.168.1.10:analogInput:1", 72.5, units="degF")
        
        # Check update counter
        assert cov.update_count == 1

    @pytest.mark.asyncio
    async def test_cov_dispatch_loop(self):
        """Test COV dispatch loop."""
        cov = COVManager()
        
        # Start dispatch loop
        import asyncio
        task = asyncio.create_task(cov.dispatch_loop())
        
        # Give it a moment to start
        await asyncio.sleep(0.1)
        
        # Dispatch an update
        await cov.dispatch_update("192.168.1.10:analogInput:1", 72.5)
        
        # Stop the loop
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


class TestBACnetModels:
    """BACnet model tests."""

    def test_point_spec_validation(self):
        """Test PointSpec validation."""
        spec = PointSpec(
            address="192.168.1.10",
            obj_type="analogInput",
            instance=1,
        )
        
        assert spec.address == "192.168.1.10"
        assert spec.obj_type == "analogInput"
        assert spec.instance == 1
        assert spec.prop == "presentValue"

    def test_device_info_creation(self):
        """Test DeviceInfo creation."""
        device = DeviceInfo(
            address="192.168.1.10",
            device_id=1001,
            name="HVAC Controller",
            vendor="Johnson Controls",
            model="VAV-2000",
            is_online=True,
            last_seen=datetime.utcnow(),
        )
        
        assert device.address == "192.168.1.10"
        assert device.device_id == 1001
        assert device.is_online is True

    @pytest.mark.asyncio
    async def test_discover_devices_in_range(self):
        """Test device discovery in specific range."""
        manager = BACnetManager(use_mock=True)
        await manager.start()
        
        # Discover in range 1000-2000
        devices = await manager.discover_devices_in_range(
            device_id_low=1000,
            device_id_high=2000,
        )
        assert isinstance(devices, list)
        
        await manager.stop()

    @pytest.mark.asyncio
    async def test_discover_range_single_device(self):
        """Test discovery for single device (low == high)."""
        manager = BACnetManager(use_mock=True)
        await manager.start()
        
        # Query single device ID 1500
        devices = await manager.discover_devices_in_range(
            device_id_low=1500,
            device_id_high=1500,
        )
        assert isinstance(devices, list)
        
        await manager.stop()
