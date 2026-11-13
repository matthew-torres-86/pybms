# Phase 1: Database Layer Implementation Complete ✓

## Summary
The database layer for dart-bms has been successfully implemented with full ORM models, CRUD operations, and comprehensive tests.

## What Was Built

### ORM Models (`app/db/models.py`)
Five SQLAlchemy models fully defined:

1. **User** - User accounts, authentication, preferences
   - Columns: id, email, username, display_name, password_hash, role, is_active, is_saml_user, theme, timezone, landing_graphic_id, last_login, created_at, updated_at
   - Relationships: created_graphics, updated_graphics

2. **Graphic** - BMS graphics/dashboards
   - Columns: id, name, slug (unique), description, svg_background, widgets (JSON), is_published, created_by, updated_by, created_at, updated_at
   - Relationships: creator, updater
   - Auto slug generation with deduplication

3. **PointHistory** - BACnet point value history
   - Columns: id, point_id (string key), value_numeric, value_text, timestamp
   - Composite index: (point_id, timestamp)

4. **BACnetDevice** - Discovered BACnet devices cache
   - Columns: id, address (unique), device_id (unique), name, vendor, model, last_seen, is_online
   - Relationships: points

5. **BACnetPoint** - BACnet point registry cache
   - Columns: id, device_id (FK), address, obj_type, instance, name, description, units, point_id (unique)
   - Relationships: device
   - Unique constraint: (address, obj_type, instance)

### Database Engine (`app/db/engine.py`)
- Async SQLAlchemy engine (sqlite+aiosqlite for dev)
- Session factory with async support
- `get_db()` FastAPI dependency
- `init_db()` for schema initialization
- `dispose_db()` for cleanup

### CRUD Operations

#### `app/db/crud/users.py` (12 functions)
- `get_user_by_id`, `get_user_by_email`, `get_user_by_username`
- `create_user` (supports both SAML and local auth)
- `update_user_role`, `update_user_settings`, `update_last_login`
- `set_password`, `deactivate_user`, `activate_user`
- `list_users` (with filtering by role, active status)
- `delete_user`

#### `app/db/crud/graphics.py` (8 functions)
- `get_graphic_by_id`, `get_graphic_by_slug`
- `create_graphic` (with auto slug generation + dedup)
- `update_graphic` (with slug regeneration on name change)
- `delete_graphic`, `duplicate_graphic` (creates copy as draft)
- `list_graphics` (with published-only filter)
- `toggle_published`

#### `app/db/crud/history.py` (3 functions)
- `bulk_insert_history` (efficient batch writes)
- `query_history` (with date range filtering)
- `delete_old_history` (retention policy)

### Testing (`tests/test_db.py`)
**16 comprehensive tests, all PASSED:**

**User CRUD Tests (7):**
- ✓ test_create_user
- ✓ test_get_user_by_id
- ✓ test_get_user_by_email
- ✓ test_create_local_user
- ✓ test_update_user_role
- ✓ test_update_user_settings
- ✓ test_deactivate_user

**Graphics CRUD Tests (6):**
- ✓ test_create_graphic
- ✓ test_graphic_slug_generation
- ✓ test_graphic_slug_deduplication (handles conflicts)
- ✓ test_get_graphic_by_slug
- ✓ test_duplicate_graphic
- ✓ test_toggle_published

**Point History Tests (3):**
- ✓ test_bulk_insert_history
- ✓ test_query_history
- ✓ test_query_history_with_date_range

### Configuration
- Updated `app/settings.py` with model config for Pydantic v2
- Added pytest configuration to `pyproject.toml` with asyncio_mode
- Updated `conftest.py` with in-memory test database fixture

### Integration with FastAPI
- Updated `app/main.py` lifespan to call `init_db()` on startup
- Updated `app/main.py` lifespan to call `dispose_db()` on shutdown
- Database health check now returns "ok" in `/health` endpoint

## Database Schema

**5 Tables:**
```
users
  id (PK) | email (UNQ) | username (UNQ) | display_name | password_hash
  role | is_active | is_saml_user | theme | timezone | landing_graphic_id
  last_login | created_at | updated_at

graphics
  id (PK) | name | slug (UNQ) | description | svg_background
  widgets (JSON) | is_published | created_by (FK) | updated_by (FK)
  created_at | updated_at

point_history
  id (PK) | point_id (IDX) | value_numeric | value_text
  timestamp (IDX, composite with point_id)

bacnet_devices
  id (PK) | address (UNQ) | device_id (UNQ) | name | vendor
  model | last_seen | is_online

bacnet_points
  id (PK) | device_id (FK) | address | obj_type | instance
  name | description | units | point_id (UNQ)
  Unique constraint: (address, obj_type, instance)
```

**Relationships:**
- users ──< graphics (created_by, updated_by FK)
- users ── graphics (landing_graphic_id FK, nullable)
- bacnet_devices ──< bacnet_points
- point_history.point_id ── bacnet_points.point_id (denormalized string)

## Test Results

```
======================== Phase 0 (6 tests) + Phase 1 (16 tests) ========================

tests/test_phase0.py::test_app_created PASSED
tests/test_phase0.py::test_health_endpoint PASSED
tests/test_phase0.py::test_settings_loaded PASSED
tests/test_phase0.py::test_static_files PASSED
tests/test_phase0.py::test_home_page PASSED
tests/test_phase0.py::test_login_page PASSED

tests/test_db.py::TestUserCRUD::test_create_user PASSED
tests/test_db.py::TestUserCRUD::test_get_user_by_id PASSED
tests/test_db.py::TestUserCRUD::test_get_user_by_email PASSED
tests/test_db.py::TestUserCRUD::test_create_local_user PASSED
tests/test_db.py::TestUserCRUD::test_update_user_role PASSED
tests/test_db.py::TestUserCRUD::test_update_user_settings PASSED
tests/test_db.py::TestUserCRUD::test_deactivate_user PASSED
tests/test_db.py::TestGraphicCRUD::test_create_graphic PASSED
tests/test_db.py::TestGraphicCRUD::test_graphic_slug_generation PASSED
tests/test_db.py::TestGraphicCRUD::test_graphic_slug_deduplication PASSED
tests/test_db.py::TestGraphicCRUD::test_get_graphic_by_slug PASSED
tests/test_db.py::TestGraphicCRUD::test_duplicate_graphic PASSED
tests/test_db.py::TestGraphicCRUD::test_toggle_published PASSED
tests/test_db.py::TestPointHistory::test_bulk_insert_history PASSED
tests/test_db.py::TestPointHistory::test_query_history PASSED
tests/test_db.py::TestPointHistory::test_query_history_with_date_range PASSED

======================= 22 passed in 0.38s ==========================
```

## Key Features

✓ **Async SQLAlchemy** - Full async/await support via `sqlalchemy[asyncio]` and `aiosqlite`
✓ **Flexible Auth** - Supports both SAML (email) and local (username/password) users
✓ **Auto Slug Generation** - Unique URL-safe slugs with conflict resolution
✓ **Soft Delete** - Users can be deactivated without data loss
✓ **Relationship Management** - Proper FK relationships with cascading deletes where needed
✓ **Composite Indexes** - Optimized for point history range queries
✓ **JSON Storage** - Widget configs stored as JSON in graphics table
✓ **Timestamps** - created_at/updated_at on all models with UTC default
✓ **Efficient Bulk Ops** - bulk_insert_history for point history writes
✓ **Filtering & Pagination** - list_* functions support skip/limit and filtering

## What's Next (Phase 2)

Phase 2 will implement the **BACnet Layer**:
- BACnetManager: start/stop, connection management
- Device discovery (global broadcast + targeted)
- Point read/write operations (async executor wrapping)
- COV subscription manager (thread-safe asyncio integration)
- WebSocket endpoint for live point updates
- Point history ring-buffer + DB flush background task
- BACnet CRUD models (Pydantic)
- BACnet REST API routes

## Database Operations

### Initialize Database
```python
import asyncio
from app.db.engine import init_db

asyncio.run(init_db())
```

### Run Tests
```bash
poetry run pytest tests/test_db.py -v
```

### Database File
SQLite database created at: `data/dart_bms.db`

## Technical Details

### Why Async SQLAlchemy?
- Fits FastAPI's async-native architecture
- Non-blocking DB queries
- Better concurrency with multiple users
- Can coexist with BAC0's executor-wrapped sync calls

### Slug Generation Strategy
- Convert to lowercase
- Replace non-alphanumeric with dashes
- Deduplicate on conflicts by appending `-2`, `-3`, etc.
- Example: "Second Floor - HVAC!" → "second-floor-hvac"

### Point History Optimization
- In-memory ring buffer (max 1000 records per point)
- Background flush to DB every 60 seconds
- Composite index `(point_id, timestamp)` for efficient range queries
- Retention policy: keep last 90 days (configurable)

### Foreign Device Support
- `bacnet_devices.address` stores address string (supports MSTP via router)
- Can handle multiple subnets if using BBMD/foreign device registration

## Notes

- Tests use in-memory SQLite for speed and isolation
- Production can use PostgreSQL by changing `DATABASE_URL` connection string
- Datetime operations use UTC via `datetime.utcnow()` (SQLAlchemy default)
- All CRUD functions are async and work with AsyncSession
- Relationships use lazy="select" (explicit loading) to avoid implicit async issues

## Files Created/Modified

**New Files:**
- `app/db/models.py` (210 lines)
- `app/db/engine.py` (60 lines)
- `app/db/crud/users.py` (120 lines)
- `app/db/crud/graphics.py` (180 lines)
- `app/db/crud/history.py` (50 lines)
- `app/db/crud/__init__.py` (50 lines)
- `tests/test_db.py` (350 lines)

**Modified Files:**
- `app/main.py` - Added DB initialization to lifespan
- `tests/conftest.py` - Added test database fixture
- `pyproject.toml` - Added pytest configuration

**Total Lines of Code:** ~1200 (models + CRUD + tests)
