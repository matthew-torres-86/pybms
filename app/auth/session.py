"""Session middleware configuration for FastAPI."""

from starlette.middleware.sessions import SessionMiddleware


def setup_session_middleware(app, secret_key: str, environment: str = "dev"):
    """Configure session middleware with secure defaults.

    Args:
        app: FastAPI app instance
        secret_key: Secret key for signing session cookies (32+ bytes recommended)
        environment: 'dev', 'preprod', or 'prod' — controls Secure flag

    Session configuration:
        - HttpOnly: True (prevent JavaScript access)
        - SameSite: "lax" (CSRF protection)
        - Secure: True if environment != 'dev' (HTTPS only in production)
        - Path: "/" (all routes)
        - Max-Age: 86400 * 7 (7 days)
    """
    secure = environment != "dev"

    app.add_middleware(
        SessionMiddleware,
        secret_key=secret_key,
        session_cookie="session",
        max_age=86400 * 7,  # 7 days
        path="/",
        domain=None,  # Browser determines from request
        same_site="lax",
        https_only=secure,
        # Note: HttpOnly is set by default in SessionMiddleware
    )
