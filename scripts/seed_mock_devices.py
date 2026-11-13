"""Create mock BACnet devices and points for testing."""
import asyncio
from datetime import datetime, timezone
from sqlalchemy import delete
from app.db.models import BACnetDevice, BACnetPoint
from app.db.engine import AsyncSessionLocal


# Mock device definitions
MOCK_DEVICES = [
    {
        "address": "192.168.1.10",
        "device_id": 100001,
        "name": "HVAC Controller - Building A",
        "vendor": "Honeywell",
        "model": "XL500",
        "points": [
            {"address": "192.168.1.10", "obj_type": "analogInput", "instance": 1, "name": "Supply Air Temp", "units": "°F"},
            {"address": "192.168.1.10", "obj_type": "analogInput", "instance": 2, "name": "Return Air Temp", "units": "°F"},
            {"address": "192.168.1.10", "obj_type": "analogValue", "instance": 1, "name": "Setpoint Temp", "units": "°F"},
            {"address": "192.168.1.10", "obj_type": "analogOutput", "instance": 1, "name": "Damper Position", "units": "%"},
            {"address": "192.168.1.10", "obj_type": "binaryInput", "instance": 1, "name": "Fan Status", "units": "On/Off"},
            {"address": "192.168.1.10", "obj_type": "binaryInput", "instance": 2, "name": "Filter Alarm", "units": "Ok/Alarm"},
        ]
    },
    {
        "address": "192.168.1.11",
        "device_id": 100002,
        "name": "Lighting Controller - Floor 1",
        "vendor": "Philips",
        "model": "Dynalite",
        "points": [
            {"address": "192.168.1.11", "obj_type": "analogOutput", "instance": 1, "name": "Zone A Brightness", "units": "%"},
            {"address": "192.168.1.11", "obj_type": "analogOutput", "instance": 2, "name": "Zone B Brightness", "units": "%"},
            {"address": "192.168.1.11", "obj_type": "binaryInput", "instance": 1, "name": "Occupancy Zone A", "units": "Occupied/Empty"},
            {"address": "192.168.1.11", "obj_type": "binaryInput", "instance": 2, "name": "Occupancy Zone B", "units": "Occupied/Empty"},
            {"address": "192.168.1.11", "obj_type": "analogInput", "instance": 1, "name": "Daylight Level", "units": "lux"},
        ]
    },
    {
        "address": "192.168.1.12",
        "device_id": 100003,
        "name": "Power Meter - Main Panel",
        "vendor": "Schneider Electric",
        "model": "ION6200",
        "points": [
            {"address": "192.168.1.12", "obj_type": "analogInput", "instance": 1, "name": "Total Power", "units": "kW"},
            {"address": "192.168.1.12", "obj_type": "analogInput", "instance": 2, "name": "Phase A Current", "units": "A"},
            {"address": "192.168.1.12", "obj_type": "analogInput", "instance": 3, "name": "Phase B Current", "units": "A"},
            {"address": "192.168.1.12", "obj_type": "analogInput", "instance": 4, "name": "Phase C Current", "units": "A"},
            {"address": "192.168.1.12", "obj_type": "analogInput", "instance": 5, "name": "Power Factor", "units": ""},
            {"address": "192.168.1.12", "obj_type": "analogInput", "instance": 6, "name": "Voltage AB", "units": "V"},
        ]
    },
    {
        "address": "192.168.1.13",
        "device_id": 100004,
        "name": "Chiller - Building A",
        "vendor": "Trane",
        "model": "CenTraVac",
        "points": [
            {"address": "192.168.1.13", "obj_type": "analogInput", "instance": 1, "name": "Chilled Water Supply Temp", "units": "°F"},
            {"address": "192.168.1.13", "obj_type": "analogInput", "instance": 2, "name": "Chilled Water Return Temp", "units": "°F"},
            {"address": "192.168.1.13", "obj_type": "analogInput", "instance": 3, "name": "Condenser Water Supply Temp", "units": "°F"},
            {"address": "192.168.1.13", "obj_type": "analogInput", "instance": 4, "name": "Condenser Water Return Temp", "units": "°F"},
            {"address": "192.168.1.13", "obj_type": "analogInput", "instance": 5, "name": "Chiller Load", "units": "%"},
            {"address": "192.168.1.13", "obj_type": "binaryInput", "instance": 1, "name": "Chiller Status", "units": "On/Off"},
            {"address": "192.168.1.13", "obj_type": "binaryInput", "instance": 2, "name": "Chiller Fault", "units": "Ok/Fault"},
        ]
    },
    {
        "address": "192.168.1.14",
        "device_id": 100005,
        "name": "Boiler - Building A",
        "vendor": "Lochinvar",
        "model": "Knight",
        "points": [
            {"address": "192.168.1.14", "obj_type": "analogInput", "instance": 1, "name": "Hot Water Supply Temp", "units": "°F"},
            {"address": "192.168.1.14", "obj_type": "analogInput", "instance": 2, "name": "Hot Water Return Temp", "units": "°F"},
            {"address": "192.168.1.14", "obj_type": "analogValue", "instance": 1, "name": "Boiler Setpoint", "units": "°F"},
            {"address": "192.168.1.14", "obj_type": "analogInput", "instance": 3, "name": "Boiler Load", "units": "%"},
            {"address": "192.168.1.14", "obj_type": "binaryInput", "instance": 1, "name": "Boiler Status", "units": "On/Off"},
            {"address": "192.168.1.14", "obj_type": "analogInput", "instance": 4, "name": "Gas Flow", "units": "CFM"},
        ]
    },
    {
        "address": "192.168.1.15",
        "device_id": 100006,
        "name": "Building Automation Server",
        "vendor": "Johnson Controls",
        "model": "N2",
        "points": [
            {"address": "192.168.1.15", "obj_type": "binaryInput", "instance": 1, "name": "System Status", "units": "Normal/Alarm"},
            {"address": "192.168.1.15", "obj_type": "analogInput", "instance": 1, "name": "Database Size", "units": "MB"},
            {"address": "192.168.1.15", "obj_type": "analogInput", "instance": 2, "name": "CPU Load", "units": "%"},
            {"address": "192.168.1.15", "obj_type": "analogInput", "instance": 3, "name": "Memory Usage", "units": "%"},
            {"address": "192.168.1.15", "obj_type": "analogInput", "instance": 4, "name": "Connected Devices", "units": "count"},
        ]
    },
]


async def seed_devices():
    """Create mock devices and points."""
    async with AsyncSessionLocal() as db:
        try:
            # Delete existing mock devices
            await db.execute(delete(BACnetPoint))
            await db.execute(delete(BACnetDevice))
            await db.commit()
            print("Cleared existing devices and points\n")
            
            # Create devices
            for device_data in MOCK_DEVICES:
                device = BACnetDevice(
                    address=device_data["address"],
                    device_id=device_data["device_id"],
                    name=device_data["name"],
                    vendor=device_data["vendor"],
                    model=device_data["model"],
                    is_online=True,
                    last_seen=datetime.now(timezone.utc),
                )
                db.add(device)
                await db.flush()
                
                print(f"✓ Created device: {device.name}")
                print(f"  Address: {device.address} | Device ID: {device.device_id}")
                
                # Create points for this device
                for point_data in device_data["points"]:
                    point_id = f"{point_data['address']}:{point_data['obj_type']}:{point_data['instance']}"
                    point = BACnetPoint(
                        device_id=device.id,
                        address=point_data["address"],
                        obj_type=point_data["obj_type"],
                        instance=point_data["instance"],
                        name=point_data["name"],
                        units=point_data["units"],
                        point_id=point_id,
                    )
                    db.add(point)
                
                print(f"  ├─ Added {len(device_data['points'])} points")
                print()
            
            await db.commit()
            print("✅ All mock devices and points created successfully!\n")
            
            # Print summary
            from sqlalchemy import select, func
            result = await db.execute(select(func.count(BACnetDevice.id)))
            device_count = result.scalar()
            
            result = await db.execute(select(func.count(BACnetPoint.id)))
            point_count = result.scalar()
            
            print("📊 Summary:")
            print(f"   Total Devices: {device_count}")
            print(f"   Total Points:  {point_count}")
            print()
            
            # List all devices
            print("📋 Devices:")
            result = await db.execute(select(BACnetDevice))
            devices = result.scalars().all()
            for dev in devices:
                result = await db.execute(select(func.count(BACnetPoint.id)).where(BACnetPoint.device_id == dev.id))
                point_count = result.scalar()
                print(f"   - {dev.name} ({point_count} points)")
            
        except Exception as e:
            print(f"❌ Error: {e}")
            import traceback
            traceback.print_exc()
            raise


if __name__ == "__main__":
    asyncio.run(seed_devices())
