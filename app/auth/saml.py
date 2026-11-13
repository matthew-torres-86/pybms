"""SAML 2.0 authentication using python3-saml."""

import os
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Depends
from fastapi.responses import RedirectResponse, HTMLResponse
from onelogin.saml2.auth import OneLogin_Saml2_Auth
from onelogin.saml2.idp_metadata_parser import OneLogin_Saml2_IdPMetadataParser
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.crud.users import get_user_by_email, create_user, update_user_last_login
from app.settings import get_settings

# Cache IdP metadata to avoid repeated fetches
_idp_metadata_cache: dict = {}
_cache_fetched_at: Optional[datetime] = None


def prepare_saml_request(request: Request) -> dict:
    """Convert Starlette Request to python3-saml request dict format.

    python3-saml expects a specific dict structure. This adapter converts
    Starlette's Request object to match that format.
    """
    # Determine base URL and path
    scheme = request.url.scheme
    host = request.headers.get("host", request.url.hostname)
    path = request.url.path
    query_string = str(request.url.query)

    # Build request dict
    req = {
        "https": "on" if scheme == "https" else "off",
        "http_host": host,
        "script_name": path,
        "request_uri": str(request.url),
        "query_string": query_string,
        "post_data": {},
        "get_data": dict(request.query_params),
    }

    # For POST requests, form data is in post_data
    # Note: request.form() can only be called once, so we handle it in routes
    return req


def get_idp_settings(metadata_url: str) -> dict:
    """Fetch and cache IdP SAML metadata.

    Downloads XML metadata from the IdP's metadata URL and parses it into
    the format required by python3-saml.
    """
    global _idp_metadata_cache, _cache_fetched_at

    # Return cached metadata if available
    if _idp_metadata_cache and _cache_fetched_at:
        now = datetime.utcnow()
        age = (now - _cache_fetched_at).total_seconds()
        if age < 3600:  # Cache for 1 hour
            return _idp_metadata_cache

    # Fetch metadata from IdP
    try:
        idp_data = OneLogin_Saml2_IdPMetadataParser.parse_remote(metadata_url)
        _idp_metadata_cache = idp_data
        _cache_fetched_at = datetime.utcnow()
        return idp_data
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch IdP metadata: {str(e)}")


def get_saml_auth(req: dict, settings) -> OneLogin_Saml2_Auth:
    """Build OneLogin SAML auth object with SP and IdP settings.

    Args:
        req: python3-saml request dict
        settings: Pydantic settings object with SAML configuration

    Returns:
        Configured OneLogin_Saml2_Auth instance
    """
    # Get IdP settings from metadata URL
    idp_settings = get_idp_settings(settings.saml_idp_metadata_url)

    # Define SP (Service Provider) settings
    sp_settings = {
        "sp": {
            "entityID": settings.saml_sp_entity_id,
            "assertionConsumerService": {
                "url": f"{settings.saml_sp_base_url}/saml/acs",
                "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST",
            },
            "singleLogoutService": {
                "url": f"{settings.saml_sp_base_url}/saml/sls",
                "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect",
            },
            "x509cert": "",
            "privateKey": "",
        },
        "idp": idp_settings.get("idp", {}),
    }

    # Merge IdP settings from metadata with SP settings
    sp_settings["idp"].update(idp_settings.get("idp", {}))

    # Create auth instance
    return OneLogin_Saml2_Auth(req, sp_settings)


async def jit_provision_user(db: AsyncSession, name_id: str, attributes: dict):
    """Just-In-Time (JIT) provision a user from SAML assertion.

    If user exists, return it. If not, create a new user from SAML attributes.

    Args:
        db: Async database session
        name_id: NameID from SAML assertion (typically email)
        attributes: Attributes dict from SAML assertion

    Returns:
        User object (new or existing)
    """
    # Check if user already exists
    user = await get_user_by_email(db, name_id)

    if not user:
        # Extract display name from attributes
        display_name = "Unknown"
        if "urn:oid:2.5.4.3" in attributes:  # CN attribute
            display_name = attributes["urn:oid:2.5.4.3"][0]
        elif "givenName" in attributes and "sn" in attributes:
            display_name = f"{attributes['givenName'][0]} {attributes['sn'][0]}"

        # Create new user from SAML
        user = await create_user(
            db,
            email=name_id,
            display_name=display_name,
            role="viewer",  # Default role for new SAML users
            is_saml_user=True,
        )

        await update_user_last_login(db, user.id)

    return user


def create_saml_router() -> APIRouter:
    """Create SAML authentication routes."""
    router = APIRouter(prefix="/api/saml", tags=["auth"])

    @router.get("/login")
    async def saml_login(request: Request):
        """Initiate SAML login flow.

        Redirects to IdP for authentication.
        """
        req = prepare_saml_request(request)
        settings = get_settings()
        auth = get_saml_auth(req, settings)

        # Build return URL (default to home page)
        return_to = request.query_params.get("next", "/")
        login_url = auth.login(return_to=return_to)

        return RedirectResponse(url=login_url)

    @router.post("/acs")
    async def saml_acs(request: Request, db: AsyncSession = Depends(get_db)):
        """SAML Assertion Consumer Service (ACS).

        IdP POSTs the SAML response here after user authentication.
        """
        # Get form data and build request dict
        form_data = await request.form()
        req = prepare_saml_request(request)
        req["post_data"] = dict(form_data)

        settings = get_settings()
        auth = get_saml_auth(req, settings)

        # Process SAML response
        auth.process_response()

        # Check for errors
        errors = auth.get_errors()
        if errors:
            return HTMLResponse(
                f"<h1>SAML Error</h1><p>{errors}</p>", status_code=400
            )

        if not auth.is_authenticated():
            return HTMLResponse(
                "<h1>Not Authenticated</h1><p>SAML response validation failed</p>",
                status_code=401,
            )

        # Extract user info from assertion
        name_id = auth.get_nameid()
        attributes = auth.get_attributes()

        if not name_id:
            return HTMLResponse(
                "<h1>Error</h1><p>No NameID in SAML response</p>",
                status_code=400,
            )

        # JIT provision user
        user = await jit_provision_user(db, name_id, attributes)

        # Set session
        request.session["user_id"] = str(user.id)
        request.session["email"] = user.email

        # Redirect using RelayState if present, else home
        relay_state = req["post_data"].get("RelayState", "/")
        return RedirectResponse(url=relay_state, status_code=303)

    @router.get("/metadata")
    async def saml_metadata(request: Request):
        """Return SP metadata XML for IdP registration."""
        req = prepare_saml_request(request)
        settings = get_settings()
        auth = get_saml_auth(req, settings)

        # Get SP metadata
        metadata = auth.get_settings().get_sp_metadata()
        errors = auth.get_settings().validate_metadata(metadata)

        if errors:
            return HTMLResponse(
                f"<h1>Metadata Error</h1><pre>{errors}</pre>",
                status_code=500,
            )

        return HTMLResponse(content=metadata, media_type="application/xml")

    @router.get("/logout")
    async def saml_logout(request: Request):
        """Initiate SAML logout (SLO).

        Clears session and redirects to IdP for logout.
        """
        request.session.clear()

        req = prepare_saml_request(request)
        settings = get_settings()
        auth = get_saml_auth(req, settings)

        logout_url = auth.logout()
        return RedirectResponse(url=logout_url)

    @router.get("/sls")
    async def saml_sls(request: Request):
        """SAML Single Logout Service (SLS).

        IdP redirects here after user logout.
        """
        req = prepare_saml_request(request)
        settings = get_settings()
        auth = get_saml_auth(req, settings)

        # Process SLO response/request
        auth.process_slo()

        errors = auth.get_errors()
        if errors:
            request.session.clear()
            return RedirectResponse(url="/login")

        # Clear session
        request.session.clear()
        return RedirectResponse(url="/login")

    return router


# Import here to avoid circular imports
from app.db.engine import get_db
from app.db.models import User


__all__ = [
    "prepare_saml_request",
    "get_saml_auth",
    "jit_provision_user",
    "create_saml_router",
]
