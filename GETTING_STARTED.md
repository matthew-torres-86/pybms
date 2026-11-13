# Getting Started with dart-bms

## Quick Start

### 1. Install Dependencies
```bash
poetry install
```

### 2. Run the Development Server
```bash
poetry run python scripts/run_dev.sh
```

Or directly:
```bash
poetry run uvicorn app.main:app --reload --port 8000
```

The server will start at **http://localhost:8000**

### 3. Access the Application

- **Home**: http://localhost:8000/
- **Login**: http://localhost:8000/login
- **Health Check**: http://localhost:8000/health
- **API Docs**: http://localhost:8000/docs (Swagger UI)
- **ReDoc**: http://localhost:8000/redoc

### 4. Run Tests

```bash
poetry run pytest tests/test_phase0.py -v
```

All Phase 0 tests should pass (6/6):
- test_app_created ✓
- test_health_endpoint ✓
- test_settings_loaded ✓
- test_static_files ✓
- test_home_page ✓
- test_login_page ✓

## Project Structure

```
dart-bms/
├── app/                      # FastAPI application
│   ├── __init__.py
│   ├── main.py              # FastAPI app factory
│   └── settings.py          # Configuration (pydantic-settings)
├── frontend/                # Frontend assets
│   ├── static/
│   │   ├── css/app.css      # Tailwind + custom properties
│   │   └── js/app.js        # Shared utilities
│   └── templates/           # Jinja2 HTML templates
│       ├── base.html
│       ├── home.html
│       ├── login.html
│       └── errors/
├── tests/                   # Test suite
│   ├── conftest.py
│   └── test_phase0.py
├── scripts/                 # Developer scripts
│   ├── run_dev.sh          # Start dev server
│   └── generate_sp_cert.sh # Generate SAML cert
├── saml/                   # SAML configuration
│   ├── certs/
│   │   ├── sp.crt          # Public cert
│   │   └── sp.key          # Private key (gitignored)
│   └── settings.json.template
├── data/                   # Runtime data
│   └── dart_bms.db         # SQLite database (gitignored)
├── env/                    # Environment files
│   ├── dev.env
│   ├── preprod.env
│   └── prod.env
├── .env.example            # Documented env vars
├── .gitignore
├── pyproject.toml          # Poetry project file
└── PHASE0_COMPLETE.md      # Phase 0 completion report
```

## Configuration

### Environment Variables

Development configuration is in `env/dev.env`:

```bash
# BACnet
BACNET_IP=127.0.0.1/24
BACNET_DEVICE_ID=3998001
BACNET_MOCK=true                    # Use mock data, no real BACnet

# SAML
SAML_IDP_METADATA_URL=https://samltest.id/saml/idp
SAML_SP_ENTITY_id=http://localhost:8000/saml/metadata
SAML_SP_BASE_URL=http://localhost:8000

# Session
SESSION_SECRET=dev_secret_key_not_for_production_32bytes_min

# Database
DATABASE_URL=sqlite+aiosqlite:///./data/dart_bms.db

# App
ENVIRONMENT=dev
LOG_LEVEL=INFO
APP_PORT=8000
```

### Generating a Real Session Secret

For production, generate a strong secret:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Then set it in your environment:
```bash
SESSION_SECRET=<generated-value>
```

## Development Workflow

### Running the Server
```bash
poetry run python scripts/run_dev.sh
```

The server will auto-reload when you make changes to Python files.

### Running Tests
```bash
poetry run pytest tests/ -v
```

### Adding Dependencies
```bash
poetry add <package-name>
```

### Type Checking
```bash
poetry run python -m mypy app/
```

## SAML Configuration (Dev)

For development, the app uses **samltest.id** as a test IdP:

1. Visit: https://samltest.id/
2. Register your SP with metadata from: http://localhost:8000/saml/metadata
3. Login via: http://localhost:8000/saml/login

For production, configure with your organization's IdP:
- Set `SAML_IDP_METADATA_URL` to your IdP's metadata URL
- Generate proper SP certificates (not self-signed)

## Local User Authentication

In addition to SAML, you can use local username/password:

1. Navigate to `/login`
2. Select "Local Account"
3. Enter username and password

Default credentials are created via `scripts/seed_admin.py` (Phase 1).

## Frontend Theme

The app supports light/dark mode:
- Click the 🌙 icon in the top-right navbar
- Theme preference is saved to browser localStorage and database
- CSS variables enable theme switching without JavaScript framework

## Database

Currently uses SQLite for development:
- Database file: `data/dart_bms.db`
- Created automatically on first startup (Phase 1)
- Migrations via Alembic (Phase 1)

## Next Steps

### Phase 1: Database Layer
Implement SQLAlchemy ORM models, Alembic migrations, and CRUD operations.

### Phase 2: BACnet Integration
Connect to BACnet/IP network, device discovery, read/write operations, COV subscriptions.

### Phase 3: Authentication
SAML login flow, local user authentication, session management, RBAC.

### Phase 4: Graphics Engine
SVG-based graphics with drag-and-drop editor and live BACnet data binding.

### Phase 5: Admin Panel & User Settings
Admin interface for user management, system configuration, graphics management.

### Phase 6: Hardening & Production Prep
Error handling, rate limiting, security headers, audit logging, deployment.

## Troubleshooting

### Port 8000 Already in Use
```bash
poetry run uvicorn app.main:app --port 8001
```

### Static Files Not Found
Ensure you're running from the project root:
```bash
cd /workspaces/dart-bms
poetry run python scripts/run_dev.sh
```

### Poetry Command Not Found
Ensure Poetry is installed:
```bash
python3 -m pip install poetry
```

### SAML Certificate Not Found
Generate it:
```bash
bash scripts/generate_sp_cert.sh
```

## Documentation

See also:
- **Implementation Plan**: `/home/vscode/.claude/plans/vectorized-hatching-waffle-agent-a14937851c967e10e.md`
- **Phase 0 Report**: `PHASE0_COMPLETE.md`
- **This Guide**: `GETTING_STARTED.md`

## Contact

Project Lead: Matt Torres (f007s4s@dartmouth.edu)
