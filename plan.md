dart-bms: Detailed Implementation Plan

1. Full Directory / File Structure

dart-bms/
├── .devcontainer/                    # EXISTING — do not modify core files
│   ├── claude.json
│   ├── devcontainer.json             # update: add libxml2-dev install to onCreateCommand
│   ├── devcontainer-lock.json
│   ├── environments.json             # update: add SAML cert/key CyberArk paths
│   └── templates/
│       ├── dev.env                   # update: add all new env vars (REDACTED)
│       ├── preprod.env
│       └── prod.env
│
├── config/                           # EXISTING — extend minimally
│   ├── __init__.py                   # update: remove planon import
│   ├── logging_config.py             # KEEP AS-IS
│   ├── planon_config.py              # KEEP (unused, harmless)
│   └── setup_environment.py          # KEEP AS-IS
│
├── env/                              # EXISTING secret env files
│   ├── dev.env                       # extend with new vars
│   ├── env.local
│   ├── preprod.env
│   └── prod.env
│
├── app/                              # NEW — main application package
│   ├── __init__.py
│   ├── main.py                       # FastAPI app factory + lifespan
│   ├── settings.py                   # pydantic-settings Settings model
│   │
│   ├── bacnet/                       # BACnet / BAC0 layer
│   │   ├── __init__.py
│   │   ├── manager.py                # BACnetManager: start/stop/state
│   │   ├── discovery.py              # Device discovery helpers
│   │   ├── operations.py             # read, write, bulk-read helpers
│   │   ├── cov.py                    # COV subscription + WS fanout
│   │   ├── history.py                # Ring-buffer + DB flush
│   │   └── models.py                 # Pydantic: DeviceInfo, PointSpec, PointValue
│   │
│   ├── auth/                         # Authentication & authorization
│   │   ├── __init__.py
│   │   ├── saml.py                   # SAML adapter, routes, JIT provision
│   │   ├── dependencies.py           # require_auth, require_operator, require_admin
│   │   └── session.py                # SessionMiddleware configuration
│   │
│   ├── db/                           # Database layer
│   │   ├── __init__.py
│   │   ├── engine.py                 # Async engine + get_db() dependency
│   │   ├── models.py                 # SQLAlchemy ORM models (all tables)
│   │   ├── crud/
│   │   │   ├── __init__.py
│   │   │   ├── users.py              # User CRUD operations
│   │   │   ├── graphics.py           # Graphics CRUD operations
│   │   │   └── history.py            # Point history write/query
│   │   └── migrations/               # Alembic
│   │       ├── env.py
│   │       ├── script.py.mako
│   │       └── versions/
│   │           └── 0001_initial.py
│   │
│   ├── api/                          # API route modules
│   │   ├── __init__.py
│   │   ├── router.py                 # Mounts all sub-routers
│   │   ├── bacnet_routes.py          # /api/bacnet/* REST endpoints
│   │   ├── graphics_routes.py        # /api/graphics/* REST endpoints
│   │   ├── admin_routes.py           # /api/admin/* REST endpoints
│   │   ├── user_routes.py            # /api/users/* REST endpoints
│   │   └── ws_routes.py              # /ws/* WebSocket endpoints
│   │
│   └── graphics/                     # Graphics engine helpers
│       ├── __init__.py
│       ├── models.py                 # Pydantic: GraphicModel, WidgetConfig, WidgetType
│       └── renderer.py               # SVG sanitizer (lxml), widget schema validator
│
├── frontend/                         # NEW — static frontend assets
│   ├── static/
│   │   ├── css/
│   │   │   ├── app.css               # Tailwind directives + CSS custom properties
│   │   │   └── themes.css            # Light/dark CSS variable sets
│   │   ├── js/
│   │   │   ├── alpine.min.js         # Alpine.js v3 (pinned, CDN fallback)
│   │   │   ├── app.js                # Shared: auth checks, WS manager, utils
│   │   │   ├── graphics-viewer.js    # Live viewer + WS data binding
│   │   │   └── graphics-editor.js    # Drag-and-drop editor
│   │   └── img/
│   │       └── dartmouth-logo.svg
│   └── templates/                    # Jinja2 HTML templates
│       ├── base.html                 # Base layout: nav, theme toggle, auth
│       ├── login.html                # SAML login landing
│       ├── home.html                 # Dashboard / graphic card grid
│       ├── graphics/
│       │   ├── viewer.html           # Live graphic display
│       │   └── editor.html           # Drag-and-drop graphic editor
│       ├── admin/
│       │   ├── index.html            # Admin panel home
│       │   ├── users.html            # User management table
│       │   ├── bacnet_status.html    # BACnet device/network status
│       │   └── graphics_list.html    # Graphics management table
│       └── errors/
│           ├── 403.html
│           └── 404.html
│
├── saml/                             # NEW — python3-saml config
│   ├── certs/                        # SP cert + key (gitignored)
│   │   ├── sp.crt                    # Public cert (safe to commit)
│   │   └── sp.key                    # PRIVATE KEY — gitignored, from CyberArk
│   └── settings.json.template        # Template; real settings.json built at startup
│
├── data/                             # NEW — runtime data (gitignored)
│   └── dart_bms.db                   # SQLite database
│
├── tests/                            # NEW — test suite
│   ├── __init__.py
│   ├── conftest.py                   # Fixtures: test app, mock BAC0, test DB
│   ├── test_bacnet.py
│   ├── test_auth.py
│   ├── test_graphics.py
│   ├── test_api.py
│   └── test_db.py
│
├── scripts/                          # NEW — dev/ops helper scripts
│   ├── generate_sp_cert.sh           # Generates self-signed SP cert/key
│   ├── seed_admin.py                 # Creates initial admin user record
│   └── run_dev.sh                    # uvicorn dev launcher
│
├── alembic.ini                       # NEW — Alembic configuration
├── pyproject.toml                    # EXISTING — add new dependencies
├── .env.example                      # NEW — documented env var template
└── .gitignore                        # update: add data/, saml/certs/*.key

---

2. Module-by-Module Breakdown

app/main.py — Application Factory & Lifespan

The entry point for the entire application.

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    await init_db()                           # Create tables if needed
    manager = BACnetManager(settings)
    await manager.start()                     # Connect to BACnet/IP
    app.state.bacnet = manager
    cov_task = asyncio.create_task(manager.cov.dispatch_loop())
    yield                                     # App serves requests
    cov_task.cancel()
    await manager.stop()

app = FastAPI(title="dart-bms", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=settings.session_secret, ...)
app.mount("/static", StaticFiles(directory="frontend/static"))
templates = Jinja2Templates(directory="frontend/templates")
app.include_router(api_router)               # /api/* and /ws/*
# HTML page routes registered here directly (GET /, /graphics/{id}, etc.)

Responsibilities:
- Instantiates the FastAPI app with lifespan context manager.
- Registers all middleware: SessionMiddleware, optional security headers middleware.
- Mounts static files and Jinja2 templates.
- Registers 403/404 exception handlers that return themed HTML pages.
- Registers HTML page routes that render templates (kept here, not in api/).

---

app/settings.py — Configuration

Single pydantic-settings BaseSettings class. Reads from environment variables and optionally a .env file.

┌───────────────────────┬─────────────────────────────────┬────────────────────────────────────────┬───────────────────────┐
│         Field         │              Type               │                Default                 │        Source         │
├───────────────────────┼─────────────────────────────────┼────────────────────────────────────────┼───────────────────────┤
│ bacnet_ip             │ str                             │ —                                      │ BACNET_IP             │
├───────────────────────┼─────────────────────────────────┼────────────────────────────────────────┼───────────────────────┤
│ bacnet_device_id      │ int                             │ —                                      │ BACNET_DEVICE_ID      │
├───────────────────────┼─────────────────────────────────┼────────────────────────────────────────┼───────────────────────┤
│ bacnet_bbmd_address   │ str | None                      │ None                                   │ BACNET_BBMD_ADDRESS   │
├───────────────────────┼─────────────────────────────────┼────────────────────────────────────────┼───────────────────────┤
│ saml_idp_metadata_url │ str                             │ —                                      │ SAML_IDP_METADATA_URL │
├───────────────────────┼─────────────────────────────────┼────────────────────────────────────────┼───────────────────────┤
│ saml_sp_entity_id     │ str                             │ —                                      │ SAML_SP_ENTITY_ID     │
├───────────────────────┼─────────────────────────────────┼────────────────────────────────────────┼───────────────────────┤
│ saml_sp_base_url      │ str                             │ —                                      │ SAML_SP_BASE_URL      │
├───────────────────────┼─────────────────────────────────┼────────────────────────────────────────┼───────────────────────┤
│ session_secret        │ str                             │ —                                      │ SESSION_SECRET        │
├───────────────────────┼─────────────────────────────────┼────────────────────────────────────────┼───────────────────────┤
│ database_url          │ str                             │ sqlite+aiosqlite:///./data/dart_bms.db │ DATABASE_URL          │
├───────────────────────┼─────────────────────────────────┼────────────────────────────────────────┼───────────────────────┤
│ log_level             │ str                             │ "INFO"                                 │ LOG_LEVEL             │
├───────────────────────┼─────────────────────────────────┼────────────────────────────────────────┼───────────────────────┤
│ environment           │ Literal["dev","preprod","prod"] │ "dev"                                  │ ENVIRONMENT           │
└───────────────────────┴─────────────────────────────────┴────────────────────────────────────────┴───────────────────────┘

Singleton via @lru_cache get_settings().

---

app/bacnet/manager.py — BACnetManager

Thin wrapper that holds the BAC0 bacnet object and owns its lifecycle.

class BACnetManager:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._bacnet = None
        self.cov: COVManager = COVManager()

    async def start(self):
        # BAC0.start() is synchronous but takes time — run in executor
        loop = asyncio.get_event_loop()
        self._bacnet = await loop.run_in_executor(
            None,
            lambda: BAC0.start(
                ip=self._settings.bacnet_ip,
                deviceId=self._settings.bacnet_device_id,
            )
        )
        # Register with BBMD if configured
        if self._settings.bacnet_bbmd_address:
            await self._register_foreign_device()

    async def stop(self):
        if self._bacnet:
            BAC0.stop(self._bacnet)

    @property
    def bacnet(self):
        if self._bacnet is None:
            raise RuntimeError("BACnet not initialized")
        return self._bacnet

Important: BAC0.start() and BAC0.stop() may be synchronous blocking calls (bacpypes3 uses its own event loop thread). Use asyncio.get_event_loop().run_in_executor(None, ...) to avoid blocking the FastAPI event loop. This is the single most important implementation detail for BAC0 + FastAPI coexistence.

---

app/bacnet/discovery.py — Device Discovery

async def discover_devices(manager: BACnetManager, global_broadcast: bool = True) -> list[DeviceInfo]:
    """Triggers BAC0 discovery and returns structured device list."""
    bacnet = manager.bacnet
    loop = asyncio.get_event_loop()
    # BAC0 discovery is sync/blocking
    await loop.run_in_executor(None, lambda: bacnet._discover(global_broadcast=global_broadcast))
    devices = []
    for addr, device in bacnet.devices.items():
        devices.append(DeviceInfo(
            address=str(addr),
            device_id=device.properties.device_id,
            name=device.properties.name,
            vendor=device.properties.vendor_name,
            model=device.properties.model_name,
        ))
    return devices

async def get_device_points(manager: BACnetManager, device_address: str) -> list[PointInfo]:
    """Reads object list from a device and returns structured point list."""
    # Uses bacnet.read to fetch objectList, then reads name/description per object

Results are cached in app.state.device_cache (a dict) with a 5-minute TTL to avoid re-reading the full object list on every dashboard load.

---

app/bacnet/operations.py — Read/Write Operations

async def read_point(manager: BACnetManager, spec: PointSpec) -> PointValue:
    """Read a single BACnet point property."""
    loop = asyncio.get_event_loop()
    value = await loop.run_in_executor(
        None,
        lambda: manager.bacnet.read(
            f"{spec.address} {spec.obj_type} {spec.instance} {spec.prop}"
        )
    )
    return PointValue(spec=spec, value=value, timestamp=datetime.utcnow())

async def read_points_bulk(manager: BACnetManager, specs: list[PointSpec]) -> list[PointValue]:
    """Read multiple points; uses readMultiple for efficiency when possible."""

async def write_point(
    manager: BACnetManager,
    spec: PointSpec,
    value: float | bool | str,
    priority: int = 10,
) -> bool:
    """Write to a BACnet point with priority array."""
    # Validate priority range: 1-16; Operator role limited to 8-16 (enforced in route)
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        None,
        lambda: manager.bacnet._write(
            f"{spec.address} {spec.obj_type} {spec.instance} "
            f"presentValue {value} - {priority}"
        )
    )
    return result is not None  # BAC0 returns None on timeout/NACK

All blocking BAC0 calls run in an executor. Write operations log: who (user_id), what (spec), value, priority, timestamp.

---

app/bacnet/cov.py — COV Subscription Manager

class COVManager:
    def __init__(self):
        self.queue: asyncio.Queue = asyncio.Queue()
        # Maps point_id → set of active WebSockets
        self._listeners: dict[str, set[WebSocket]] = defaultdict(set)
        # Maps point_id → COV subscription handle
        self._subscriptions: dict[str, Any] = {}

    def subscribe(self, bacnet, spec: PointSpec, lifetime: int = 300):
        """Register a COV subscription with the BACnet device."""
        point_id = f"{spec.address}:{spec.obj_type}:{spec.instance}"
        if point_id not in self._subscriptions:
            # BAC0 COV callback — will be called by BAC0's internal thread
            def on_cov(value):
                # Thread-safe: schedule put_nowait on the asyncio loop
                asyncio.get_event_loop().call_soon_threadsafe(
                    self.queue.put_nowait,
                    {"point_id": point_id, "value": value,
                     "timestamp": datetime.utcnow().isoformat()}
                )
            self._subscriptions[point_id] = bacnet.COVSubscription(
                f"{spec.address} {spec.obj_type} {spec.instance}",
                callback=on_cov,
                lifetime=lifetime,
            )

    def add_ws_listener(self, ws: WebSocket, specs: list[PointSpec]):
        for spec in specs:
            point_id = f"{spec.address}:{spec.obj_type}:{spec.instance}"
            self._listeners[point_id].add(ws)

    def remove_ws_listener(self, ws: WebSocket):
        for listeners in self._listeners.values():
            listeners.discard(ws)

    async def dispatch_loop(self):
        """Background task: pulls from queue, fans out to WebSockets."""
        while True:
            update = await self.queue.get()
            dead = set()
            for ws in self._listeners.get(update["point_id"], set()):
                try:
                    await ws.send_json({"type": "value_update", "data": update})
                except (WebSocketDisconnect, RuntimeError):
                    dead.add(ws)
            for ws in dead:
                self.remove_ws_listener(ws)

---

app/bacnet/history.py — Point History

class PointHistoryBuffer:
    """In-memory ring buffer; flushed to DB every 60 seconds."""
    def __init__(self, maxlen: int = 1000):
        self._buffer: dict[str, deque] = defaultdict(lambda: deque(maxlen=maxlen))
        self._dirty: set[str] = set()

    def record(self, point_id: str, value: float | str, timestamp: datetime):
        self._buffer[point_id].append((timestamp, value))
        self._dirty.add(point_id)

    def get_recent(self, point_id: str, limit: int = 100) -> list[tuple]:
        return list(self._buffer[point_id])[-limit:]

    async def flush_to_db(self, db: AsyncSession):
        """Called every 60s by background task."""
        for point_id in self._dirty:
            records = list(self._buffer[point_id])
            await bulk_insert_history(db, point_id, records)
        self._dirty.clear()

---

app/auth/saml.py — SAML Integration

The most complex module. Key implementation notes:

Request adapter — python3-saml requires a specific dict format; Starlette's Request doesn't match natively:
async def prepare_saml_request(request: Request) -> dict:
    form_data = {}
    if request.method == "POST":
        form = await request.form()
        form_data = dict(form)
    return {
        "https": "on" if request.url.scheme == "https" else "off",
        "http_host": request.headers.get("host", request.url.hostname),
        "script_name": request.url.path,
        "request_uri": str(request.url),
        "query_string": str(request.url.query),
        "post_data": form_data,
    }

IdP metadata caching — Fetch once per hour, not on every request:
_idp_metadata_cache: dict = {}
_cache_fetched_at: datetime | None = None

def get_idp_settings(metadata_url: str) -> dict:
    global _idp_metadata_cache, _cache_fetched_at
    if _cache_fetched_at is None or \
       (datetime.utcnow() - _cache_fetched_at).seconds > 3600:
        parsed = OneLogin_Saml2_IdPMetadataParser.parse_remote(metadata_url)
        _idp_metadata_cache = parsed
        _cache_fetched_at = datetime.utcnow()
    return _idp_metadata_cache

SAML routes — Four routes registered directly on the main router (no auth dependency):
- GET /saml/login → builds auth, calls auth.login(), returns RedirectResponse(auth.get_last_request_id()_or_redirect_url).
- POST /saml/acs → calls auth.process_response(). Checks auth.is_authenticated(). Calls jit_provision(). Sets request.session["user_id"]. Redirects to /.
- GET /saml/metadata → returns auth.get_settings().get_sp_metadata() as text/xml.
- GET /saml/sls → auth.process_slo(), clear session, redirect to /login.

JIT provisioning:
async def jit_provision(db: AsyncSession, name_id: str, attributes: dict) -> User:
    user = await get_user_by_email(db, name_id)
    if not user:
        display_name = attributes.get("displayName", [name_id])[0]
        user = await create_user(db, email=name_id, display_name=display_name, role="viewer")
    await update_last_login(db, user.id)
    return user

---

app/auth/dependencies.py — FastAPI Dependencies

async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    user_id = request.session.get("user_id")
    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")
    user = await get_user_by_id(db, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or inactive")
    return user

ROLE_ORDER = {"viewer": 0, "operator": 1, "admin": 2}

def require_role(minimum_role: str):
    async def dep(user: User = Depends(get_current_user)) -> User:
        if ROLE_ORDER.get(user.role, 0) < ROLE_ORDER[minimum_role]:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user
    return dep

require_auth = Depends(get_current_user)
require_operator = Depends(require_role("operator"))
require_admin = Depends(require_role("admin"))

---

app/db/engine.py

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

engine = create_async_engine(
    get_settings().database_url,
    echo=False,
    connect_args={"check_same_thread": False},  # SQLite specific
)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

---

app/graphics/renderer.py — SVG Sanitizer

Security-critical: users upload arbitrary SVGs that get stored and rendered to all users.

from lxml import etree

ALLOWED_SVG_ELEMENTS = {
    'svg', 'g', 'rect', 'circle', 'ellipse', 'line', 'polyline', 'polygon',
    'path', 'text', 'tspan', 'image', 'use', 'defs', 'symbol',
    'linearGradient', 'radialGradient', 'stop', 'clipPath', 'mask',
    'pattern', 'title', 'desc',
}
BLOCKED_ATTRIBUTES = {
    'onclick', 'onload', 'onerror', 'onmouseover', 'onfocus', 'onblur',
    'onchange', 'onsubmit', 'onkeydown', 'onkeyup', 'onkeypress',
    # all 'on*' event handlers
}

def sanitize_svg(svg_str: str) -> str:
    """Parse SVG with lxml and strip dangerous elements/attributes."""
    root = etree.fromstring(svg_str.encode())
    _sanitize_node(root)
    return etree.tostring(root, encoding="unicode")

def _sanitize_node(node: etree._Element):
    tag = etree.QName(node.tag).localname
    if tag == 'script' or tag == 'foreignObject':
        node.getparent().remove(node)
        return
    # Remove event handler attributes and javascript: hrefs
    for attr in list(node.attrib):
        local = etree.QName(attr).localname
        val = node.attrib[attr]
        if local.lower().startswith('on') or \
           (local == 'href' and val.strip().lower().startswith('javascript:')):
            del node.attrib[attr]
    for child in list(node):
        _sanitize_node(child)

Size limit: reject SVGs over 500KB before parsing.

---

3. Database Schema

Table: users

┌────────────────────┬──────────────┬────────────────────────────┬─────────────────────────────┐
│       Column       │     Type     │        Constraints         │            Notes            │
├────────────────────┼──────────────┼────────────────────────────┼─────────────────────────────┤
│ id                 │ INTEGER      │ PK, autoincrement          │                             │
├────────────────────┼──────────────┼────────────────────────────┼─────────────────────────────┤
│ email              │ VARCHAR(255) │ UNIQUE, NOT NULL, INDEX    │ SAML NameID                 │
├────────────────────┼──────────────┼────────────────────────────┼─────────────────────────────┤
│ display_name       │ VARCHAR(255) │ NOT NULL                   │ From SAML attributes        │
├────────────────────┼──────────────┼────────────────────────────┼─────────────────────────────┤
│ role               │ VARCHAR(20)  │ NOT NULL, DEFAULT 'viewer' │ 'admin'/'operator'/'viewer' │
├────────────────────┼──────────────┼────────────────────────────┼─────────────────────────────┤
│ is_active          │ BOOLEAN      │ NOT NULL, DEFAULT TRUE     │ Soft delete                 │
├────────────────────┼──────────────┼────────────────────────────┼─────────────────────────────┤
│ theme              │ VARCHAR(10)  │ DEFAULT 'light'            │ 'light'/'dark'              │
├────────────────────┼──────────────┼────────────────────────────┼─────────────────────────────┤
│ timezone           │ VARCHAR(50)  │ DEFAULT 'America/New_York' │ IANA tz string              │
├────────────────────┼──────────────┼────────────────────────────┼─────────────────────────────┤
│ landing_graphic_id │ INTEGER      │ FK→graphics.id, NULLABLE   │ NULL = show dashboard       │
├────────────────────┼──────────────┼────────────────────────────┼─────────────────────────────┤
│ last_login         │ DATETIME     │ NULLABLE                   │ UTC, updated on each ACS    │
├────────────────────┼──────────────┼────────────────────────────┼─────────────────────────────┤
│ created_at         │ DATETIME     │ NOT NULL, DEFAULT now      │ UTC                         │
├────────────────────┼──────────────┼────────────────────────────┼─────────────────────────────┤
│ updated_at         │ DATETIME     │ NOT NULL, ON UPDATE        │ UTC                         │
└────────────────────┴──────────────┴────────────────────────────┴─────────────────────────────┘

Table: graphics

┌────────────────┬──────────────┬─────────────────────────┬────────────────────────────────────┐
│     Column     │     Type     │       Constraints       │               Notes                │
├────────────────┼──────────────┼─────────────────────────┼────────────────────────────────────┤
│ id             │ INTEGER      │ PK, autoincrement       │                                    │
├────────────────┼──────────────┼─────────────────────────┼────────────────────────────────────┤
│ name           │ VARCHAR(255) │ NOT NULL                │ Display name                       │
├────────────────┼──────────────┼─────────────────────────┼────────────────────────────────────┤
│ slug           │ VARCHAR(255) │ UNIQUE, NOT NULL        │ URL-safe, auto-generated from name │
├────────────────┼──────────────┼─────────────────────────┼────────────────────────────────────┤
│ description    │ TEXT         │ NULLABLE                │                                    │
├────────────────┼──────────────┼─────────────────────────┼────────────────────────────────────┤
│ svg_background │ TEXT         │ NOT NULL                │ Sanitized SVG markup               │
├────────────────┼──────────────┼─────────────────────────┼────────────────────────────────────┤
│ widgets        │ TEXT         │ NOT NULL                │ JSON array of WidgetConfig         │
├────────────────┼──────────────┼─────────────────────────┼────────────────────────────────────┤
│ is_published   │ BOOLEAN      │ NOT NULL, DEFAULT FALSE │ Unpublished = admin/editor only    │
├────────────────┼──────────────┼─────────────────────────┼────────────────────────────────────┤
│ created_by     │ INTEGER      │ FK→users.id, NOT NULL   │                                    │
├────────────────┼──────────────┼─────────────────────────┼────────────────────────────────────┤
│ updated_by     │ INTEGER      │ FK→users.id, NULLABLE   │                                    │
├────────────────┼──────────────┼─────────────────────────┼────────────────────────────────────┤
│ created_at     │ DATETIME     │ NOT NULL                │                                    │
├────────────────┼──────────────┼─────────────────────────┼────────────────────────────────────┤
│ updated_at     │ DATETIME     │ NOT NULL                │                                    │
└────────────────┴──────────────┴─────────────────────────┴────────────────────────────────────┘

Slug generation: re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-'). On conflict, append -2, -3, etc.

Table: point_history

┌───────────────┬──────────────┬───────────────────┬───────────────────────────────────┐
│    Column     │     Type     │    Constraints    │               Notes               │
├───────────────┼──────────────┼───────────────────┼───────────────────────────────────┤
│ id            │ INTEGER      │ PK, autoincrement │                                   │
├───────────────┼──────────────┼───────────────────┼───────────────────────────────────┤
│ point_id      │ VARCHAR(128) │ NOT NULL, INDEX   │ "{address}:{obj_type}:{instance}" │
├───────────────┼──────────────┼───────────────────┼───────────────────────────────────┤
│ value_numeric │ REAL         │ NULLABLE          │ Analog values                     │
├───────────────┼──────────────┼───────────────────┼───────────────────────────────────┤
│ value_text    │ VARCHAR(64)  │ NULLABLE          │ Enum/binary (e.g. "active")       │
├───────────────┼──────────────┼───────────────────┼───────────────────────────────────┤
│ timestamp     │ DATETIME     │ NOT NULL, INDEX   │ UTC                               │
└───────────────┴──────────────┴───────────────────┴───────────────────────────────────┘

Composite index: (point_id, timestamp) for efficient range queries.

Retention policy: Background task deletes rows older than 90 days (configurable via HISTORY_RETENTION_DAYS env var).

Table: bacnet_devices (discovery cache)

┌───────────┬──────────────┬─────────────────────────┬───────────────────────────┐
│  Column   │     Type     │       Constraints       │           Notes           │
├───────────┼──────────────┼─────────────────────────┼───────────────────────────┤
│ id        │ INTEGER      │ PK, autoincrement       │                           │
├───────────┼──────────────┼─────────────────────────┼───────────────────────────┤
│ address   │ VARCHAR(64)  │ UNIQUE, NOT NULL        │ BACnet address string     │
├───────────┼──────────────┼─────────────────────────┼───────────────────────────┤
│ device_id │ INTEGER      │ UNIQUE, NOT NULL        │ BACnet Device Instance    │
├───────────┼──────────────┼─────────────────────────┼───────────────────────────┤
│ name      │ VARCHAR(255) │ NULLABLE                │                           │
├───────────┼──────────────┼─────────────────────────┼───────────────────────────┤
│ vendor    │ VARCHAR(255) │ NULLABLE                │                           │
├───────────┼──────────────┼─────────────────────────┼───────────────────────────┤
│ model     │ VARCHAR(255) │ NULLABLE                │                           │
├───────────┼──────────────┼─────────────────────────┼───────────────────────────┤
│ last_seen │ DATETIME     │ NULLABLE                │ Updated on each discovery │
├───────────┼──────────────┼─────────────────────────┼───────────────────────────┤
│ is_online │ BOOLEAN      │ NOT NULL, DEFAULT FALSE │                           │
└───────────┴──────────────┴─────────────────────────┴───────────────────────────┘

Table: bacnet_points (point registry cache)

┌─────────────┬──────────────┬────────────────────────────────┬───────────────────────────────────┐
│   Column    │     Type     │          Constraints           │               Notes               │
├─────────────┼──────────────┼────────────────────────────────┼───────────────────────────────────┤
│ id          │ INTEGER      │ PK, autoincrement              │                                   │
├─────────────┼──────────────┼────────────────────────────────┼───────────────────────────────────┤
│ device_id   │ INTEGER      │ FK→bacnet_devices.id, NOT NULL │                                   │
├─────────────┼──────────────┼────────────────────────────────┼───────────────────────────────────┤
│ address     │ VARCHAR(64)  │ NOT NULL                       │ BACnet address                    │
├─────────────┼──────────────┼────────────────────────────────┼───────────────────────────────────┤
│ obj_type    │ VARCHAR(32)  │ NOT NULL                       │ e.g. "analogInput"                │
├─────────────┼──────────────┼────────────────────────────────┼───────────────────────────────────┤
│ instance    │ INTEGER      │ NOT NULL                       │                                   │
├─────────────┼──────────────┼────────────────────────────────┼───────────────────────────────────┤
│ name        │ VARCHAR(255) │ NULLABLE                       │ From objectName property          │
├─────────────┼──────────────┼────────────────────────────────┼───────────────────────────────────┤
│ description │ TEXT         │ NULLABLE                       │ From description property         │
├─────────────┼──────────────┼────────────────────────────────┼───────────────────────────────────┤
│ units       │ VARCHAR(32)  │ NULLABLE                       │ Engineering units string          │
├─────────────┼──────────────┼────────────────────────────────┼───────────────────────────────────┤
│ point_id    │ VARCHAR(128) │ UNIQUE, NOT NULL               │ "{address}:{obj_type}:{instance}" │
└─────────────┴──────────────┴────────────────────────────────┴───────────────────────────────────┘

Unique constraint: (address, obj_type, instance) — natural key.

ERD (text)

users ──────< graphics  (created_by, updated_by FK)
users ──────  graphics  (landing_graphic_id FK, nullable)
bacnet_devices ──< bacnet_points
point_history.point_id ══ bacnet_points.point_id  (denormalized string, no FK)

---

4. API Route Table

BACnet Routes — /api/bacnet

┌────────┬─────────────────────────────────────────┬──────────────┬────────────────────────────────────────────────────────────────────────────────────────┐
│ Method │                  Path                   │ Minimum Role │                                      Description                                       │
├────────┼─────────────────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────────────────────────┤
│ GET    │ /api/bacnet/status                      │ Viewer       │ Connection status, device count, COV subscription count                                │
├────────┼─────────────────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────────────────────────┤
│ POST   │ /api/bacnet/discover                    │ Admin        │ Trigger global broadcast discovery; returns device list                                │
├────────┼─────────────────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────────────────────────┤
│ GET    │ /api/bacnet/devices                     │ Viewer       │ List known devices from DB cache                                                       │
├────────┼─────────────────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────────────────────────┤
│ GET    │ /api/bacnet/devices/{address}           │ Viewer       │ Device detail + cached point list                                                      │
├────────┼─────────────────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────────────────────────┤
│ POST   │ /api/bacnet/devices/{address}/refresh   │ Admin        │ Re-read point list from device; update DB cache                                        │
├────────┼─────────────────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────────────────────────┤
│ GET    │ /api/bacnet/points/read                 │ Viewer       │ Read single point; query: address, obj_type, instance, prop?                           │
├────────┼─────────────────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────────────────────────┤
│ POST   │ /api/bacnet/points/read-bulk            │ Viewer       │ Read multiple points; body: list[PointSpec]                                            │
├────────┼─────────────────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────────────────────────┤
│ POST   │ /api/bacnet/points/write                │ Operator     │ Write point; body: {spec, value, priority}; priority 8-16 for Operator, 1-16 for Admin │
├────────┼─────────────────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────────────────────────┤
│ GET    │ /api/bacnet/points/{point_id}/history   │ Viewer       │ History query; params: start, end, limit=100                                           │
├────────┼─────────────────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────────────────────────┤
│ POST   │ /api/bacnet/points/{point_id}/subscribe │ Viewer       │ Add server-side COV subscription (auto-subscribed when WS opens)                       │
└────────┴─────────────────────────────────────────┴──────────────┴────────────────────────────────────────────────────────────────────────────────────────┘

Graphics Routes — /api/graphics

┌────────┬──────────────────────────────┬──────────────┬────────────────────────────────────────────────────────────────────┐
│ Method │             Path             │ Minimum Role │                            Description                             │
├────────┼──────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────┤
│ GET    │ /api/graphics                │ Viewer       │ List published graphics (id, name, slug, updated_at)               │
├────────┼──────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────┤
│ GET    │ /api/graphics/all            │ Admin        │ List all graphics including unpublished                            │
├────────┼──────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────┤
│ POST   │ /api/graphics                │ Admin        │ Create graphic; body: {name, description} → returns id + empty SVG │
├────────┼──────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────┤
│ GET    │ /api/graphics/{id}           │ Viewer       │ Full graphic JSON (svg_background + widgets)                       │
├────────┼──────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────┤
│ GET    │ /api/graphics/slug/{slug}    │ Viewer       │ Get graphic by slug                                                │
├────────┼──────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────┤
│ PATCH  │ /api/graphics/{id}           │ Admin        │ Update name/description/svg/widgets/published                      │
├────────┼──────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────┤
│ DELETE │ /api/graphics/{id}           │ Admin        │ Delete graphic (checks no user has it as landing)                  │
├────────┼──────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────┤
│ POST   │ /api/graphics/{id}/duplicate │ Admin        │ Clone graphic with "{name} (copy)"                                 │
├────────┼──────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────┤
│ POST   │ /api/graphics/{id}/publish   │ Admin        │ Toggle is_published                                                │
├────────┼──────────────────────────────┼──────────────┼────────────────────────────────────────────────────────────────────┤
│ POST   │ /api/graphics/upload-svg     │ Admin        │ multipart/form-data SVG upload; returns sanitized SVG string       │
└────────┴──────────────────────────────┴──────────────┴────────────────────────────────────────────────────────────────────┘

Admin Routes — /api/admin

┌────────┬────────────────────────────────┬──────────────┬────────────────────────────────────────────────────┐
│ Method │              Path              │ Minimum Role │                    Description                     │
├────────┼────────────────────────────────┼──────────────┼────────────────────────────────────────────────────┤
│ GET    │ /api/admin/users               │ Admin        │ List users; params: role?, is_active?, skip, limit │
├────────┼────────────────────────────────┼──────────────┼────────────────────────────────────────────────────┤
│ GET    │ /api/admin/users/{id}          │ Admin        │ User detail                                        │
├────────┼────────────────────────────────┼──────────────┼────────────────────────────────────────────────────┤
│ PATCH  │ /api/admin/users/{id}/role     │ Admin        │ Change role; body: {"role": "operator"}            │
├────────┼────────────────────────────────┼──────────────┼────────────────────────────────────────────────────┤
│ PATCH  │ /api/admin/users/{id}/activate │ Admin        │ Toggle active; body: {"is_active": bool}           │
├────────┼────────────────────────────────┼──────────────┼────────────────────────────────────────────────────┤
│ DELETE │ /api/admin/users/{id}          │ Admin        │ Hard delete (warns if user owns graphics)          │
├────────┼────────────────────────────────┼──────────────┼────────────────────────────────────────────────────┤
│ GET    │ /api/admin/saml/sp-metadata    │ Admin        │ Returns SP metadata XML for IdP registration       │
├────────┼────────────────────────────────┼──────────────┼────────────────────────────────────────────────────┤
│ GET    │ /api/admin/bacnet/network      │ Admin        │ Full device list with online status + point counts │
├────────┼────────────────────────────────┼──────────────┼────────────────────────────────────────────────────┤
│ GET    │ /api/admin/system/info         │ Admin        │ App version, DB stats, uptime, BAC0 version        │
└────────┴────────────────────────────────┴──────────────┴────────────────────────────────────────────────────┘

User Routes — /api/users

┌────────┬────────────────────────┬──────────────┬────────────────────────────────────────────┐
│ Method │          Path          │ Minimum Role │                Description                 │
├────────┼────────────────────────┼──────────────┼────────────────────────────────────────────┤
│ GET    │ /api/users/me          │ Viewer       │ Current user profile + settings            │
├────────┼────────────────────────┼──────────────┼────────────────────────────────────────────┤
│ PATCH  │ /api/users/me/settings │ Viewer       │ Update theme, timezone, landing_graphic_id │
└────────┴────────────────────────┴──────────────┴────────────────────────────────────────────┘

SAML Routes (no auth dependency)

┌────────┬────────────────┬──────────────────────────────────────────┐
│ Method │      Path      │               Description                │
├────────┼────────────────┼──────────────────────────────────────────┤
│ GET    │ /saml/login    │ Redirect to IdP                          │
├────────┼────────────────┼──────────────────────────────────────────┤
│ POST   │ /saml/acs      │ Assertion Consumer Service; sets session │
├────────┼────────────────┼──────────────────────────────────────────┤
│ GET    │ /saml/metadata │ SP metadata XML                          │
├────────┼────────────────┼──────────────────────────────────────────┤
│ GET    │ /saml/logout   │ Initiate SLO                             │
├────────┼────────────────┼──────────────────────────────────────────┤
│ GET    │ /saml/sls      │ Single Logout Service callback           │
└────────┴────────────────┴──────────────────────────────────────────┘

WebSocket Routes

┌──────────┬────────────┬─────────────────────────────────────┬───────────────────────┐
│ Protocol │    Path    │                Auth                 │      Description      │
├──────────┼────────────┼─────────────────────────────────────┼───────────────────────┤
│ WS       │ /ws/points │ Session cookie checked on handshake │ Live COV value stream │
└──────────┴────────────┴─────────────────────────────────────┴───────────────────────┘

WebSocket protocol:
- Client → Server on connect: {"subscribe": [{"address": "...", "obj_type": "...", "instance": 0}]}
- Server → Client on COV: {"type": "value_update", "data": {"point_id": "...", "value": 72.3, "timestamp": "..."}}
- Server → Client on error: {"type": "error", "message": "..."}
- Session cookie is checked during the WebSocket HTTP handshake (before upgrade). If invalid → close with 4001.

HTML Page Routes (FastAPI returns TemplateResponse)

┌────────┬─────────────────────┬──────────────┬────────────────────────────────────┐
│ Method │        Path         │ Minimum Role │              Template              │
├────────┼─────────────────────┼──────────────┼────────────────────────────────────┤
│ GET    │ /                   │ Viewer       │ home.html                          │
├────────┼─────────────────────┼──────────────┼────────────────────────────────────┤
│ GET    │ /login              │ None         │ login.html                         │
├────────┼─────────────────────┼──────────────┼────────────────────────────────────┤
│ GET    │ /graphics/{id}      │ Viewer       │ graphics/viewer.html               │
├────────┼─────────────────────┼──────────────┼────────────────────────────────────┤
│ GET    │ /graphics/{id}/edit │ Admin        │ graphics/editor.html               │
├────────┼─────────────────────┼──────────────┼────────────────────────────────────┤
│ GET    │ /graphics/new       │ Admin        │ graphics/editor.html (empty state) │
├────────┼─────────────────────┼──────────────┼────────────────────────────────────┤
│ GET    │ /admin              │ Admin        │ admin/index.html                   │
├────────┼─────────────────────┼──────────────┼────────────────────────────────────┤
│ GET    │ /admin/users        │ Admin        │ admin/users.html                   │
├────────┼─────────────────────┼──────────────┼────────────────────────────────────┤
│ GET    │ /admin/bacnet       │ Admin        │ admin/bacnet_status.html           │
├────────┼─────────────────────┼──────────────┼────────────────────────────────────┤
│ GET    │ /admin/graphics     │ Admin        │ admin/graphics_list.html           │
├────────┼─────────────────────┼──────────────┼────────────────────────────────────┤
│ GET    │ /health             │ None         │ JSON (not HTML)                    │
└────────┴─────────────────────┴──────────────┴────────────────────────────────────┘

---

5. Frontend Pages

base.html

- Full-page layout with:
  - Top navbar: Dartmouth logo, page title, theme toggle (moon/sun SVG icon button), user display name + role badge, logout link.
  - Left sidebar (collapsible on mobile via Alpine x-show): links to Home, each published graphic (dynamic via window.__graphics), Admin section (if window.__userRole === 'admin').
  - Main content <slot> block.
- Loads: alpine.min.js (deferred), app.css (Tailwind), app.js.
- Embeds <meta name="user-role" content="{{ user.role }}"> and <meta name="user-id" content="{{ user.id }}"> for JS role checks.
- Theme initialization (before paint, no FOUC):
<script>
  const t = localStorage.getItem('theme') || '{{ user.theme }}';
  document.documentElement.classList.toggle('dark', t === 'dark');
</script>
- Alpine x-data on <body>:
{ theme: localStorage.getItem('theme') || 'light',
  toggleTheme() {
    this.theme = this.theme === 'light' ? 'dark' : 'light';
    localStorage.setItem('theme', this.theme);
    document.documentElement.classList.toggle('dark', this.theme === 'dark');
    fetch('/api/users/me/settings', {method:'PATCH',
      body: JSON.stringify({theme: this.theme}),
      headers: {'Content-Type':'application/json'}});
  }
}

login.html

- Extends base.html with no sidebar, minimal chrome.
- Centered card with Dartmouth logo.
- "Sign in with Dartmouth SSO" button → GET /saml/login.
- Flash message if ?error=session_expired in query string.

home.html

- Extends base.html.
- Welcome card: "Welcome back, {name}" with role badge.
- Quick stats row: connected devices count, point count, active COV subscriptions.
- Graphics grid: card per published graphic with name, description, "Open" button. Admin sees "+ Create Graphic" card.
- Graphics list fetched on page load via fetch('/api/graphics') in Alpine.

graphics/viewer.html

- Full-bleed SVG canvas (max-width: 100%; height: auto; for responsiveness).
- Widget overlays: <div class="canvas-overlay" style="position:relative">:
  - <img> or inline <svg> as background.
  - Per widget: <div class="widget" style="position:absolute; left:{{x}}%; top:{{y}}%" data-widget-id="{{id}}" data-point-id="{{point_id}}" data-widget-type="{{type}}">.
  - Value label: <span class="widget-value">--</span>.
  - Status indicator: <div class="indicator" data-on-color="#22c55e" data-off-color="#ef4444">.
  - Gauge: inline SVG arc with data-min, data-max.
  - Setpoint editor: <input type="number" class="setpoint-input" {% if role != 'operator' and role != 'admin' %}disabled{% endif %}> with debounced write.
  - Nav button: <a href="/graphics/{{target_id}}" class="nav-btn">{{label}}</a>.
- Alpine component graphicsViewer in graphics-viewer.js:
  - Opens WebSocket on init().
  - subscribePoints() sends {"subscribe": [...]} based on all data-point-id attributes.
  - handleUpdate(msg) finds element by data-point-id, dispatches to type-specific handler.
  - Auto-reconnect on WS close.
- Mobile: touch events work naturally; no hover dependencies; gauge uses SVG which scales.

graphics/editor.html

- Three-column layout (responsive: stacks on mobile):
  - Left panel: Widget palette — drag handles for each widget type.
  - Center: SVG canvas with draggable widget handles overlaid.
  - Right panel: Inspector — shows selected widget's properties form.
- Toolbar: "Upload SVG Background" button, "Save" button, "Preview" link, "Publish/Unpublish" toggle, "Delete Graphic" button.
- Point picker modal: triggered from inspector when clicking "Pick Point". Shows:
  a. Device list (from /api/bacnet/devices).
  b. Point list for selected device (from /api/bacnet/devices/{address}).
  c. Confirm selection → populates inspector fields.
- graphics-editor.js state management:
{
  graphic: { id, name, svg_background, widgets: [] },
  selectedWidgetId: null,
  isDirty: false,
  async loadGraphic(id) { ... },
  renderWidgets() { ... },
  addWidget(type) { /* creates widget with UUID, default position center */ },
  dragStart(e, widgetId) { ... },
  dragMove(e) { /* updates widget x/y in state */ },
  dragEnd(e) { this.isDirty = true; },
  selectWidget(id) { this.selectedWidgetId = id; },
  updateWidget(id, patch) { /* merges patch into widget in state */ this.isDirty = true; },
  async saveGraphic() { /* PATCH /api/graphics/{id} */ this.isDirty = false; },
  async uploadSVG(file) { /* POST /api/graphics/upload-svg */ },
}
- Touch support: touchstart/touchmove/touchend mapped to drag handlers.

admin/index.html

- Summary cards (using CSS grid): Total users, Users by role breakdown, Total graphics, Published graphics, BACnet device count, Online device count.
- Quick links to sub-pages with descriptive icons.
- "System Info" collapsible section: app version, database size, BAC0 version, uptime.

admin/users.html

- Table with Alpine x-data="{ users: [] }" populated via fetch('/api/admin/users').
- Columns: Email, Display Name, Role (select dropdown), Active (toggle), Last Login, Actions.
- Role select: x-on:change="patchRole(user.id, $event.target.value)" → PATCH /api/admin/users/{id}/role.
- Active toggle: checkbox → PATCH /api/admin/users/{id}/activate.
- Delete button: confirms before DELETE /api/admin/users/{id}.
- Role badge colors: Admin=red pill, Operator=amber pill, Viewer=blue pill.

admin/bacnet_status.html

- "Re-discover Devices" button → POST /api/bacnet/discover with loading spinner.
- Device table: Address, Device ID, Name, Vendor, Model, Online (green/red dot), Last Seen.
- Expandable row → shows cached point list for that device.
- BACnet connection status banner at top.

admin/graphics_list.html

- Table: Name, Slug, Published (toggle), Created By, Updated At.
- Actions: Edit (→ /graphics/{id}/edit), Duplicate, Delete.
- "New Graphic" button → POST /api/graphics → redirect to editor.
- Publish toggle: inline PATCH /api/graphics/{id}/publish.

---

6. Implementation Phases

Phase 0: Project Foundation (1–2 days)

Goal: Clean scaffold, all deps installed, app starts.

1. pyproject.toml — Add all new dependencies (see §10 below).
2. config/__init__.py — Remove planon import (not installed). Keep get_logger.
3. app/settings.py — Write full Settings model.
4. .env.example — Document every env var with descriptions and example values.
5. env/dev.env — Add new vars as VAR=value (dev defaults, non-secret) or VAR=REDACTED (secrets).
6. .devcontainer/devcontainer.json — Update onCreateCommand to install libxml2-dev libxslt-dev before Python setup.
7. data/ — Create with .gitkeep. Add to .gitignore: data/*.db, saml/certs/*.key.
8. saml/ — Create directory structure; write settings.json.template.
9. scripts/generate_sp_cert.sh — openssl req -x509 command.
10. alembic.ini + app/db/migrations/env.py — Initialize Alembic targeting async engine.
11. app/main.py — Bare FastAPI app: health endpoint, static files, Jinja2 (no BACnet/SAML yet).
12. scripts/run_dev.sh — uvicorn app.main:app --reload --host 0.0.0.0 --port 8000.
13. tests/conftest.py — Empty fixtures skeleton.

Gate: uvicorn app.main:app starts. GET /health returns {"status":"ok"}. pytest collects 0 tests, exits 0.

---

Phase 1: Database Layer (1 day)

Goal: ORM models + migrations + CRUD tested.

1. app/db/models.py — All 5 SQLAlchemy ORM models.
2. alembic revision --autogenerate -m "initial" — Review and clean up generated migration.
3. alembic upgrade head — Apply to data/dart_bms.db.
4. app/db/engine.py — get_db() dependency, init_db().
5. app/db/crud/users.py, graphics.py, history.py — All CRUD functions.
6. tests/test_db.py — Cover all CRUD operations with in-memory SQLite.

Gate: pytest tests/test_db.py passes. sqlite3 data/dart_bms.db ".tables" shows all 5 tables.

---

Phase 2: BACnet Layer (2–3 days)

Goal: BACnet connects, discovers devices, reads/writes, WebSocket delivers COV.

1. app/bacnet/models.py
2. app/bacnet/manager.py — With executor wrapping.
3. app/main.py — Wire in lifespan with BACnetManager.
4. app/bacnet/discovery.py
5. app/bacnet/operations.py
6. app/bacnet/cov.py
7. app/bacnet/history.py
8. app/api/bacnet_routes.py — All REST endpoints (no auth yet).
9. app/api/ws_routes.py — WebSocket endpoint.
10. app/api/router.py — Include bacnet routes.
11. tests/test_bacnet.py — Mock BAC0 operations.

Key implementation notes:
- BAC0.start() is synchronous and may take 2-5 seconds. Run in executor, do not block event loop.
- BAC0's COV callback fires on its internal thread. Use call_soon_threadsafe() to post to asyncio queue.
- For dev without a real BACnet network: add a BACNET_MOCK=true env var that uses a MockBACnetManager with pre-loaded fake data.

Gate: Against BAC0 simulator or real device:
- POST /api/bacnet/discover returns device list.
- GET /api/bacnet/points/read?... returns a value.
- WebSocket client receives COV updates.
- pytest tests/test_bacnet.py passes.

---

Phase 3: Authentication (2 days)

Goal: SAML login flow end-to-end, auth guards on all routes.

1. app/auth/session.py — SessionMiddleware setup.
2. app/main.py — Add SessionMiddleware.
3. app/auth/saml.py — Full SAML module.
4. app/auth/dependencies.py — Auth dependency chain.
5. app/api/bacnet_routes.py — Add auth dependencies to all routes.
6. scripts/seed_admin.py — Creates admin@dartmouth.edu as Admin role.
7. frontend/templates/login.html
8. tests/test_auth.py — Mock session, verify 401/403.

SAML SP cert must exist before testing. Run scripts/generate_sp_cert.sh.

For IdP testing without full Dartmouth SSO: Configure SAML_IDP_METADATA_URL=https://samltest.id/saml/idp. Upload /saml/metadata output to samltest.id. Full browser round-trip works.

Gate:
- GET /saml/metadata returns valid SP metadata XML.
- Unauthenticated GET /api/bacnet/status → 401.
- Viewer calling POST /api/bacnet/points/write → 403.
- Full SAML browser login flow completes; session set; GET /api/users/me returns user data.

---

Phase 4: Graphics Engine (2–3 days)

Goal: Create, store, view, and edit graphics with live BACnet data binding.

1. app/graphics/models.py — All Pydantic widget models.
2. app/graphics/renderer.py — SVG sanitizer + widget validator.
3. app/db/crud/graphics.py — Full CRUD with slug generation.
4. app/api/graphics_routes.py — All endpoints.
5. app/api/router.py — Include graphics routes.
6. frontend/templates/graphics/viewer.html + graphics-viewer.js.
7. frontend/templates/graphics/editor.html + graphics-editor.js.
8. tests/test_graphics.py — SVG sanitization, widget validation, CRUD.

Widget rendering detail for viewer:
SVG background rendered as <img src="data:image/svg+xml;base64,..."> or inline.
Canvas div has position:relative.
Each widget div has:
  position: absolute
  left: calc({{x}}% - {{width/2}}px)   <- centers widget at x
  top:  calc({{y}}% - {{height/2}}px)

Gate:
- Create graphic via API → upload SVG → add 2 widgets → save.
- /graphics/{id} renders with live COV values updating in real time.
- /graphics/{id}/edit loads, drag widget to new position, save → persists on reload.
- Viewer on mobile Safari: layout is usable, touch works.
- XSS test: upload SVG with <script>alert(1)</script> → sanitized, no alert.

---

Phase 5: Admin Panel & User Settings (1–2 days)

Goal: Admin can manage users and graphics; users can set preferences.

1. app/api/admin_routes.py — All admin endpoints.
2. app/api/user_routes.py — Me + settings endpoints.
3. app/api/router.py — Include both.
4. frontend/templates/base.html — Full layout with theme toggle.
5. frontend/templates/home.html — Dashboard.
6. frontend/templates/admin/ — All 4 admin HTML files.
7. frontend/static/css/app.css + themes.css — Tailwind + dark mode vars.
8. tests/test_api.py — Admin route tests, role enforcement.

Light/dark mode: Use Tailwind's darkMode: 'class' strategy. The dark class on <html> enables dark variants. themes.css defines --color-bg, --color-text, etc., overridden in .dark {}. All component colors use CSS vars.

Gate:
- Admin changes user role in UI → role takes effect immediately (session invalidated or re-checked on next request).
- Deactivated user → 401 on next request.
- Theme toggle persists across page refresh and across devices (DB-persisted, not just localStorage).

---

Phase 6: Hardening & Production Prep (2 days)

Goal: Secure, observable, deployable.

1. Error handling: All routes wrapped in try/except. BACnet errors categorized (timeout → 504, bad address → 400, write failed → 502).
2. Rate limiting: Add slowapi to POST /api/bacnet/points/write (10/min per user) and POST /api/bacnet/discover (1/min).
3. Security headers middleware: X-Frame-Options: DENY, X-Content-Type-Options: nosniff, Referrer-Policy: strict-origin, Permissions-Policy: camera=(), microphone=().
4. Input validation: Pydantic field validators for BACnet address format, priority range (1-16), SVG size limit.
5. Structured audit logging: Auth events, write operations, admin actions → structured INFO logs including user_id, action, target, result.
6. GET /health: Returns {"status":"ok","bacnet":"connected","db":"ok","version":"0.1.0","uptime":123}. Used by load balancer health checks.
7. WebSocket reconnect: Client-side auto-reconnect with exponential backoff (3s, 6s, 12s, max 60s).
8. Alembic migration script: Add 0001_initial.py with op.create_table(...) for all tables (not auto-generated — write explicitly for stability).
9. .gitignore audit: Ensure data/, saml/certs/*.key, env/*.env (except templates) are excluded.
10. BACNET_MOCK=true mode: For deployments where BACnet isn't available; returns fake data. Useful for UI dev without network access.

---

7. Architectural Decisions & Rationale

Blocking BAC0 Calls → Executor

BAC0's underlying bacpypes3 uses its own asyncio event loop in a separate thread. Direct await on BAC0 calls would deadlock because they're not coroutines — they're synchronous calls that internally block waiting for BACnet responses. All BAC0 calls go through loop.run_in_executor(None, ...) to offload to the threadpool without blocking FastAPI's event loop. This is the single most critical implementation detail.

COV Over Polling

COV (Change of Value) is BACnet's native push mechanism. Polling every device on a fixed interval wastes network bandwidth on stable points, introduces fixed latency, and doesn't scale past ~100 points. COV subscriptions have millisecond latency and zero network overhead when values are stable. The tradeoff: COV subscriptions expire (we set lifetime=300 seconds) and must be renewed; the COVManager handles renewal automatically.

SQLite Over PostgreSQL

A single-building BMS at Dartmouth will have <100 devices, <10,000 points, and <50 concurrent users. SQLite with aiosqlite provides sufficient performance, zero external dependencies, file-level backups, and trivial setup. SQLAlchemy's dialect abstraction makes future migration to PostgreSQL a one-line connection string change.

SVG + Absolute HTML Overlay (Not Canvas/WebGL)

Engineers draw floor plans in AutoCAD or Inkscape, export SVG. Storing the SVG and overlaying HTML widget <div>s means:
- No proprietary format — any SVG works.
- Widget data binding is trivial DOM manipulation.
- Accessibility is preserved (screen readers, keyboard nav).
- No build step or complex rendering library.
- Mobile-friendly by default (SVG viewBox scales naturally).

Alpine.js Over React/Vue

For a facilities management tool used primarily by building engineers:
- No build toolchain = simpler dev setup (Python devs can contribute).
- Server-rendered HTML with Alpine "sprinkles" = familiar mental model.
- Jinja2 templates with Alpine directives handle all interactivity.
- 15KB CDN-loaded, no bundler, works offline with pinned local copy.
- The drag-and-drop editor is the only complex JS; it's self-contained in graphics-editor.js.

SAML (Not OAuth/OIDC)

Dartmouth uses Shibboleth IdP which is SAML 2.0. While Shibboleth supports OIDC in newer versions, SAML is the proven, supported integration path for Dartmouth systems. The generic SAML_IDP_METADATA_URL setting means dart-bms works with any SAML 2.0 IdP — not locked to Dartmouth's.

BACnetManager Wrapper (Not Raw app.state.bacnet = bacnet)

Direct app.state.bacnet = await BAC0.start(...) works but: (1) makes mock injection for testing awkward, (2) provides no introspection of connection state, (3) couples startup logic into main.py. The wrapper:
- Encapsulates lifecycle.
- Owns the COVManager.
- Swappable with MockBACnetManager in tests via app.state.bacnet = mock.
- Can add retry/reconnect logic without changing callers.

SAML SP Cert in saml/certs/

The SP private key is in .gitignore and deployed via CyberArk (consistent with existing setup_environment.py pattern). The environments.json will include CyberArk paths for the cert/key. For dev, scripts/generate_sp_cert.sh generates a local self-signed pair. The public cert (sp.crt) can be committed — it's safe to share and needed for IdP registration.

---

8. Verification / Testing Approach

Unit Tests Structure

tests/conftest.py — Core fixtures:
@pytest.fixture
async def db():
    """In-memory SQLite, fresh schema per test."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal(bind=engine)() as session:
        yield session

@pytest.fixture
def mock_bacnet_manager():
    """Returns a MagicMock that mimics BACnetManager."""
    m = MagicMock()
    m.bacnet.read.return_value = 72.5
    m.bacnet._write.return_value = "ACK"
    m.bacnet.devices = {}  # populate in individual tests
    return m

@pytest.fixture
async def client(mock_bacnet_manager, db):
    """Async test client with mocked BACnet and in-memory DB."""
    app.state.bacnet = mock_bacnet_manager
    async with AsyncClient(app=app, base_url="http://test") as c:
        yield c

@pytest.fixture
async def authed_client(client, db):
    """Client with a seeded Viewer user session."""
    user = await create_user(db, email="test@dartmouth.edu", role="viewer")
    client.cookies["session"] = encode_session({"user_id": user.id})
    yield client, user

@pytest.fixture
async def admin_client(client, db):
    """Client with a seeded Admin user session."""
    user = await create_user(db, email="admin@dartmouth.edu", role="admin")
    client.cookies["session"] = encode_session({"user_id": user.id})
    yield client, user

tests/test_db.py — Database CRUD:
- Create user, fetch by email, update role.
- Create graphic, fetch by slug, duplicate (verify slug dedupe).
- Bulk insert history, range query returns correct rows.
- Deactivated user is_active=False.

tests/test_bacnet.py — BACnet operations (all with mock):
- read_point() calls bacnet.read with correctly formatted string.
- write_point() calls bacnet._write with correct priority.
- write_point() returns False when bacnet._write returns None (timeout).
- COV callback posts to queue; dispatch_loop sends to subscribed WebSocket.
- Discovery parses bacnet.devices correctly.

tests/test_auth.py — Auth layer:
- Unauthenticated GET /api/bacnet/status → 401.
- Viewer POST /api/bacnet/points/write → 403.
- Operator POST /api/bacnet/points/write → 200.
- Admin GET /api/admin/users → 200.
- Viewer GET /api/admin/users → 403.
- Inactive user session → 401.
- Mock SAML ACS: post fake SAMLResponse payload → verify jit_provision called → verify session set.

tests/test_graphics.py — Graphics engine:
- sanitize_svg() removes <script> tags.
- sanitize_svg() removes onclick attributes.
- sanitize_svg() removes javascript: hrefs.
- sanitize_svg() preserves valid SVG content.
- validate_widgets() raises on unknown widget type.
- validate_widgets() raises on missing required field (e.g. point for value_label).
- Graphic CRUD: create → fetch → update widgets → delete.
- Slug generation: spaces→dashes, lowercase, dedup.

tests/test_api.py — HTTP integration:
- GET /api/graphics returns only published graphics for Viewer.
- GET /api/graphics/all returns all for Admin.
- POST /api/graphics/upload-svg with XSS SVG → returns sanitized version.
- PATCH /api/admin/users/{id}/role changes role in DB.
- GET /api/users/me returns current user fields.
- PATCH /api/users/me/settings updates theme in DB.

Integration / Manual Verification Checklist

BACnet:
- [ ] POST /api/bacnet/discover on real or simulated BACnet network returns at least 1 device.
- [ ] GET /api/bacnet/points/read?... returns a valid value with correct type.
- [ ] POST /api/bacnet/points/write with Operator role changes point value (verify at device).
- [ ] WebSocket /ws/points: open, subscribe to point, see COV updates arrive as point changes.
- [ ] MSTP device (via IP router): appears in discovery, is readable.

SAML:
- [ ] GET /saml/metadata returns XML parseable by IdP admin.
- [ ] GET /saml/login redirects to IdP login page.
- [ ] Complete SAML round-trip in browser: login → ACS → redirected to /.
- [ ] JIT provision: new SAML user gets Viewer role; existing user role preserved.
- [ ] GET /saml/logout → SLO → session cleared → redirect to /login.

Graphics:
- [ ] Upload a real floor plan SVG (from Inkscape): renders correctly.
- [ ] Add value label widget bound to a live BACnet point: value updates in real time.
- [ ] Add status indicator: color changes with binary point state.
- [ ] Add setpoint editor as Operator: input changes write to BACnet point.
- [ ] Setpoint editor as Viewer: input is disabled/hidden.
- [ ] Nav button: clicking navigates to target graphic.
- [ ] Mobile (iPhone Safari): viewer layout fits screen, touch works.

Admin:
- [ ] Change user role in Admin UI: takes effect on next API call.
- [ ] Deactivate user: existing session gets 401 within 1 request.
- [ ] "Re-discover" in BACnet status updates device list.

Security:
- [ ] Upload SVG with <script>alert(document.cookie)</script> → sanitized, no alert in viewer.
- [ ] Upload SVG with <img onerror="alert(1)"> → attribute removed.
- [ ] Direct POST to /api/bacnet/points/write without session → 401.
- [ ] Session cookie is HttpOnly, SameSite=Lax, Secure in preprod/prod.
- [ ] GET /saml/metadata shows correct ACS URL and entity ID.

---

9. Environment Variables Reference (.env.example)

# ── BACnet ────────────────────────────────────────────────────────────────────
# Network interface IP + subnet mask for BAC0 binding
# Format: "192.168.1.10/24"
BACNET_IP=192.168.1.10/24

# This server's BACnet Device Instance number (must be unique on network)
BACNET_DEVICE_ID=3998001

# Optional: BBMD address for cross-subnet foreign device registration
# Leave empty if BACnet is on same subnet as this server
BACNET_BBMD_ADDRESS=

# Set to "true" to use mock BACnet (no real network needed; for UI dev)
BACNET_MOCK=false

# ── SAML ──────────────────────────────────────────────────────────────────────
# Full URL to IdP SAML metadata (XML document)
# Dartmouth Shibboleth: https://idp.dartmouth.edu/idp/shibboleth
SAML_IDP_METADATA_URL=https://idp.dartmouth.edu/idp/shibboleth

# SP Entity ID (URI that identifies this application to the IdP)
SAML_SP_ENTITY_ID=https://bms.dartmouth.edu/saml/metadata

# Base URL of this application (used to build ACS URL in SP metadata)
SAML_SP_BASE_URL=https://bms.dartmouth.edu

# ── Session ───────────────────────────────────────────────────────────────────
# Secret key for signing session cookies (32+ random bytes as hex string)
# Generate: python3 -c "import secrets; print(secrets.token_hex(32))"
SESSION_SECRET=REDACTED

# ── Database ──────────────────────────────────────────────────────────────────
# SQLAlchemy async connection URL
DATABASE_URL=sqlite+aiosqlite:///./data/dart_bms.db

# Point history retention in days (older records deleted by background task)
HISTORY_RETENTION_DAYS=90

# ── App ───────────────────────────────────────────────────────────────────────
# Environment: dev | preprod | prod
# Controls: Secure cookie flag, debug mode, log verbosity
ENVIRONMENT=dev

LOG_LEVEL=INFO

# Port for uvicorn (used in run_dev.sh)
APP_PORT=8000

---

10. pyproject.toml Additions

[project]
name = "dart-bms"
version = "0.1.0"
description = "Dartmouth Building Management System"
authors = [{name = "Matt Torres", email = "f007s4s@dartmouth.edu"}]
requires-python = ">=3.12"
dependencies = [
    "bac0 (>=2026.7.25,<2027.0.0)",
    "fastapi>=0.115.0",
    "uvicorn[standard]>=0.30.0",
    "python3-saml>=1.16.0",
    "lxml>=5.0.0",           # C-compiled; needs libxml2-dev + libxslt-dev
    "starlette-session>=0.4.0",
    "sqlalchemy[asyncio]>=2.0.0",
    "aiosqlite>=0.20.0",
    "alembic>=1.13.0",
    "pydantic-settings>=2.4.0",
    "jinja2>=3.1.0",
    "python-multipart>=0.0.9",  # Required for FastAPI form/file upload
    "aiofiles>=23.0.0",
    "itsdangerous>=2.2.0",
    "slowapi>=0.1.9",           # Rate limiting
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0.0",
    "pytest-asyncio>=0.23.0",
    "httpx>=0.27.0",            # AsyncClient for testing
    "pytest-cov>=5.0.0",
    "faker>=25.0.0",
]

devcontainer.json onCreateCommand update:
"onCreateCommand": "sudo apt-get install -y libxml2-dev libxslt-dev && python3 config/setup_environment.py"

---

11. Critical Non-Obvious Implementation Patterns

BAC0 + FastAPI Coexistence

BAC0's start() is synchronous and may block for seconds. Never call it from an async context without an executor:
# WRONG — blocks FastAPI event loop:
self._bacnet = BAC0.start(ip=..., deviceId=...)

# CORRECT — offloads to thread pool:
loop = asyncio.get_event_loop()
self._bacnet = await loop.run_in_executor(None, lambda: BAC0.start(ip=..., deviceId=...))

Similarly for every bacnet.read() and bacnet._write() call in route handlers.

Thread-Safe COV Callback → Asyncio Queue

BAC0 fires COV callbacks on its internal thread. asyncio.Queue.put_nowait() is not thread-safe:
# WRONG — race condition:
self.queue.put_nowait(update)

# CORRECT — schedules on the event loop from another thread:
loop = asyncio.get_event_loop()
loop.call_soon_threadsafe(self.queue.put_nowait, update)

SAML ACS Must Process POST Body Once

Starlette's request.form() can only be consumed once. Cache it:
async def prepare_saml_request(request: Request) -> dict:
    # Store form data before it's consumed
    if request.method == "POST":
        form = await request.form()   # consume once
        post_data = dict(form)
    else:
        post_data = {}
    # ... build dict

Session Auth on WebSocket Upgrade

FastAPI/Starlette's SessionMiddleware populates request.session for HTTP requests. For WebSocket, the middleware runs on the initial HTTP upgrade request, so websocket.session is available:
@router.websocket("/ws/points")
async def points_ws(websocket: WebSocket, db: AsyncSession = Depends(get_db)):
    user_id = websocket.session.get("user_id")
    if not user_id:
        await websocket.close(code=4001)
        return
    user = await get_user_by_id(db, user_id)
    if not user or not user.is_active:
        await websocket.close(code=4001)
        return
    await websocket.accept()
    # ... subscribe and dispatch

SVG Background in Viewer (Avoid XSS via innerHTML)

Never inject the sanitized SVG via innerHTML from JavaScript — even sanitized SVG could be exploited if the sanitizer has gaps. Instead, have Jinja2 render the SVG server-side as an inline <svg> element in the HTML template. The sanitizer runs at save time (not render time), so the stored SVG is already clean:
{# In viewer.html — SVG is server-rendered, not JS-injected #}
<div class="canvas-container">
  {{ graphic.svg_background | safe }}  {# sanitized at upload time #}
  <div class="widget-layer">
    {% for widget in graphic.widgets %}
      {# widget HTML rendered here by Jinja2 #}
    {% endfor %}
  </div>
</div>

Alpine.js WebSocket Reconnect Pattern

// In app.js — shared utility
function managedWebSocket(url, onMessage) {
    let ws = null;
    let backoff = 3000;
    function connect() {
        ws = new WebSocket(url);
        ws.onopen = () => { backoff = 3000; };  // reset on success
        ws.onmessage = (e) => onMessage(JSON.parse(e.data));
        ws.onclose = () => setTimeout(connect, backoff = Math.min(backoff * 2, 60000));
        ws.onerror = () => ws.close();
    }
    connect();
    return { send: (data) => ws?.readyState === 1 && ws.send(JSON.stringify(data)) };
}

---

12. Implementation Order Summary

Phase 0 (1-2d):  pyproject.toml → settings → main.py skeleton → health → tests baseline
Phase 1 (1d):    DB models → Alembic → CRUD → test_db.py
Phase 2 (2-3d):  BACnet manager → discovery → ops → COV → WS → test_bacnet.py
Phase 3 (2d):    Session → SAML routes → auth deps → protect routes → test_auth.py
Phase 4 (2-3d):  Graphics models → SVG sanitizer → routes → viewer UI → editor UI → test_graphics.py
Phase 5 (1-2d):  Admin routes → user settings → admin HTML → home → themes → test_api.py
Phase 6 (2d):    Error handling → rate limiting → security headers → audit logging → production checklist

Total estimated time: 11–17 dev-days for one developer. With two developers (backend + frontend split), 7–10 days is achievable.

Critical path: Phase 0 → Phase 1 → Phase 3 → Phase 4 (viewer) is the minimum viable path to something stakeholders can see and test. BACnet (Phase 2) can run in parallel with Phase 3 if using BACNET_MOCK=true.

❯ @"Plan (agent)" Can you also add local users, not just saml users?

Understood. Let me update the implementation plan to include local user authentication alongside SAML. I'll modify the relevant sections to support both authentication methods.

  Ran 1 shell command

Perfect! I've updated the implementation plan to include comprehensive support for local user authentication alongside SAML. Here's a summary of what was added:

Local User Authentication Additions

Key Changes:

1. Database Schema — Extended users table with:
   - username: VARCHAR(255), UNIQUE, for local login
   - password_hash: VARCHAR(255) for bcrypt-hashed passwords
   - is_saml_user: BOOLEAN flag to distinguish auth method
2. New Module — app/auth/local.py:
   - hash_password() / verify_password() using bcrypt
   - authenticate_local_user() to validate username/password
3. New API Routes — /auth/:
   - POST /auth/login — local username/password login
   - POST /auth/logout — clears session (works for both auth types)
   - GET /auth/me — returns current user
4. Password Management:
   - Admin can set/reset user passwords via POST /api/admin/users/{id}/set-password
   - Users can self-change password via POST /api/users/me/password (with old password verification)
   - SAML users cannot set passwords (password_hash = NULL)
5. Unified Session — Both SAML and local auth converge on the same session mechanism (request.session["user_id"]), so all existing auth dependencies work unchanged.
6. Login UI — Updated login.html shows both options:
   - "Sign in with Dartmouth SSO" (SAML)
   - "Local Account" form (username/password)
7. Bootstrap — Updated scripts/seed_admin.py creates initial admin user with local credentials (must be changed on first login).
8. Dependencies — Added passlib[bcrypt] to pyproject.toml.

Why This Design?

- Development/testing without SAML IdP dependency
- Fallback auth if Dartmouth SAML is down
- Service accounts (API clients with long-lived credentials)
- Pre-provisioned accounts by admin without JIT
- Same session mechanism for both methods — no auth layer duplication
- bcrypt hashing provides strong password protection against brute force

The plan now supports a fully hybrid authentication system where users can authenticate via SAML (production) or local credentials (dev/fallback). All admin and RBAC logic remains unchanged.