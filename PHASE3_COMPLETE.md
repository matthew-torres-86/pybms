# Phase 3: Authentication & Authorization - COMPLETE ✅

**Status:** Fully implemented and tested  
**Date:** 2026-11-13  
**Tests:** 54 passing (19 new for Phase 3)

## Summary

Phase 3 implements comprehensive authentication and authorization for dart-bms, supporting both SAML 2.0 (single sign-on) and local username/password credentials. Role-based access control (RBAC) protects all BACnet API endpoints.

## Key Features Implemented

### 1. Dual Authentication Methods
- **SAML 2.0 SSO:** Integrates with Dartmouth's IdP for enterprise authentication
  - Assertion Consumer Service (ACS) endpoint handles IdP responses
  - Just-in-Time (JIT) provisioning auto-creates users on first login
  - Single Logout Service (SLS) for IdP-initiated logout
  - Metadata endpoint for IdP registration
  
- **Local Authentication:** Username/password for development and fallback
  - Bcrypt password hashing (12 rounds, 72-byte truncation limit)
  - User self-service password changes
  - Admin password reset for users

### 2. Session Management
- Starlette SessionMiddleware with secure cookies
- 24-hour session TTL
- HTTPS-only flag in production
- SameSite=Lax for CSRF protection

### 3. Role-Based Access Control (RBAC)
**Three roles with hierarchy:**
- **viewer** (level 0): Read-only access to BACnet data
  - Can view devices and points
  - Can read historical data
  - Cannot modify any data
  
- **operator** (level 1): Can modify point values
  - Inherits all viewer permissions
  - Can write to BACnet points
  - Cannot discover devices
  
- **admin** (level 2): Full system control
  - Inherits all operator permissions
  - Can trigger device discovery
  - Can perform administrative functions

### 4. Protected Endpoints
| Endpoint | Method | Auth Required | Role Required |
|---|---|---|---|
| `/api/bacnet/status` | GET | ✅ User | viewer |
| `/api/bacnet/devices` | GET | ✅ User | viewer |
| `/api/bacnet/points/read` | POST | ✅ User | viewer |
| `/api/bacnet/points/read-bulk` | POST | ✅ User | viewer |
| `/api/bacnet/points/history` | GET | ✅ User | viewer |
| `/api/bacnet/points/write` | POST | ✅ User | operator |
| `/api/bacnet/discover` | POST | ✅ User | admin |
| `/api/auth/login` | POST | ❌ None | — |
| `/api/auth/logout` | POST | ✅ User | viewer |
| `/api/auth/password` | POST | ✅ User | viewer |
| `/api/auth/password/{id}` | POST | ✅ User | admin |
| `/api/saml/login` | GET | ❌ None | — |
| `/api/saml/acs` | POST | ❌ None | — |
| `/api/saml/sls` | GET | ❌ None | — |
| `/api/saml/metadata` | GET | ❌ None | — |
| `/api/saml/logout` | GET | ✅ User | viewer |

## Files Created/Modified

### New Files
- `app/auth/local.py` - Local password authentication with bcrypt hashing
- `app/auth/dependencies.py` - FastAPI dependency functions for auth guards
- `app/auth/saml.py` - SAML 2.0 authentication handler
- `app/api/auth_routes.py` - Auth endpoints (login, logout, password change)

### Modified Files
- `app/db/models.py` - Added `username`, `password_hash`, `is_saml_user` fields to User
- `app/db/crud/users.py` - Added user creation and password management functions
- `app/api/bacnet_routes.py` - Added RBAC guards to all BACnet endpoints
- `app/api/__init__.py` - Registered auth and SAML routers
- `app/main.py` - SessionMiddleware configuration
- `tests/conftest.py` - Test fixtures for auth testing

### Database Schema Changes
User table additions:
```sql
ALTER TABLE users ADD COLUMN username VARCHAR(255) UNIQUE NULLABLE;
ALTER TABLE users ADD COLUMN password_hash VARCHAR(255) NULLABLE;
ALTER TABLE users ADD COLUMN is_saml_user BOOLEAN NOT NULL DEFAULT TRUE;
CREATE INDEX ix_users_username ON users(username);
```

## Authentication Flows

### SAML Login Flow
```
1. User clicks "Sign in with Dartmouth"
2. App redirects to IdP login (GET /api/saml/login)
3. User authenticates at IdP
4. IdP POSTs SAML response to ACS endpoint (POST /api/saml/acs)
5. App verifies signature and extracts user attributes
6. JIT provision user if new (or update last_login if existing)
7. Set session cookie and redirect to home page
```

### Local Login Flow
```
1. User enters username/password at login form
2. POST /api/auth/login with credentials
3. App verifies username exists and password matches hash
4. Set session cookie and return success
```

### Logout Flow
```
1. User clicks logout or app calls POST /api/auth/logout
2. Session cookie cleared on client
3. User redirected to login page
4. Next request to protected endpoint returns 401 Unauthorized
```

## Security Considerations

✅ **Password Security**
- Bcrypt hashing with 12 rounds (takes ~100ms to hash, resistant to GPU attacks)
- 72-byte truncation (bcrypt's maximum), longer passwords auto-hashed via bcrypt
- Password change requires old password verification

✅ **Session Security**
- Secure session cookies (HttpOnly, SameSite=Lax)
- HTTPS-only flag in production
- 24-hour expiration with refresh on each request

✅ **SAML Security**
- XML signature validation (python3-saml handles)
- Metadata fetch with caching to avoid repeated network calls
- NameID as unique user identifier

✅ **RBAC**
- Dependency injection prevents privilege escalation
- Role checks happen server-side on every request
- No client-side role storage

⚠️ **Known Limitations**
- SAML only supports HTTP-Redirect binding for login requests
- Password recovery not yet implemented (admin must reset)
- No audit logging (planned for Phase 6)

## Testing

### Test Coverage
- **Password Hashing:** 4 tests (hash, verify correct/incorrect, empty password)
- **Local Auth:** 4 tests (success, wrong password, not found, SAML users)
- **Auth Endpoints:** 6 tests (login, logout, password change)
- **RBAC:** 5 tests (viewer read, viewer can't write, operator write, viewer can't discover, admin discover)

### Example Test Flow
```python
# Create and authenticate a user
user = await create_user(db, username="operator", password_hash=hash_password("pass"), role="operator")
response = await client.post("/api/auth/login", json={"username": "operator", "password": "pass"})
assert response.status_code == 200

# Try to write (allowed for operator)
response = await client.post("/api/bacnet/points/write", json={...})
assert response.status_code in [503, 502]  # BACnet error, not auth error
```

## Configuration

### Environment Variables
```bash
# Session security
SESSION_SECRET=<32+ random bytes for session signing>

# SAML (if using SSO)
SAML_IDP_METADATA_URL=https://idp.example.com/metadata
SAML_SP_ENTITY_ID=https://bms.example.com/api/saml/metadata
SAML_SP_BASE_URL=https://bms.example.com

# BACnet
BACNET_MOCK=true  # Set to false with real hardware
```

### Initial Admin Setup
```bash
# Create bootstrap admin with known credentials
python scripts/seed_admin.py  # Creates admin:CHANGEME

# Change admin password on first login
POST /api/auth/password
{
  "old_password": "CHANGEME",
  "new_password": "<new-secure-password>"
}
```

## Integration with Other Phases

- **Phase 0 (Foundation):** Uses session middleware from Phase 0
- **Phase 1 (Database):** Extends User model with auth fields
- **Phase 2 (BACnet):** Adds RBAC guards to all BACnet endpoints
- **Phase 4 (Graphics):** Will use `user.id` for graphics ownership
- **Phase 5 (Admin Panel):** Will use require_admin guard for user management
- **Phase 6 (Hardening):** Will add audit logging and rate limiting

## Next Steps (Phase 4+)

1. **Phase 4 - Graphics Engine:**
   - Bind graphics to user accounts (user_id FK)
   - Use `get_current_user` to check ownership on edit/delete

2. **Phase 5 - Admin Panel:**
   - User management endpoints (list, create, edit, deactivate)
   - Role assignment UI
   - Audit log viewer

3. **Phase 6 - Hardening:**
   - Password complexity requirements
   - Login rate limiting (fail-safe after 5 attempts)
   - Audit logging for all auth events
   - SAML assertion caching to prevent replay attacks
   - IP-based session pinning for high-security deployments

## Deployment Notes

- **SAML in Production:** Must use HTTPS; IdP will reject HTTP ACS URLs
- **Local Auth Development:** Safe for development, enable SAML for production
- **Session Secret:** Generate with `python -c "import secrets; print(secrets.token_hex(32))"`
- **Database Migrations:** Run `alembic upgrade head` before deploying Phase 3
