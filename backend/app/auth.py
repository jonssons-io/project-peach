"""Clerk JWT authentication for FastAPI."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings

logger = logging.getLogger(__name__)

# auto_error=False so a missing header becomes our own 401 Problem JSON, not FastAPI's default.
security = HTTPBearer(auto_error=False)

_REQUIRED_CLAIMS = ["exp", "iat", "sub"]

# Cache for Clerk JWKS keys
_jwks_client: jwt.PyJWKClient | None = None


@dataclass(frozen=True)
class AuthContext:
    """Verified JWT principal. `user_id` is the Clerk user id (`sub`)."""

    user_id: str


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _get_jwks_client() -> jwt.PyJWKClient:
    """Get or create a cached JWKS client for Clerk."""
    global _jwks_client
    if _jwks_client is None:
        jwks_url = f"{settings.clerk_issuer}/.well-known/jwks.json"
        _jwks_client = jwt.PyJWKClient(jwks_url, cache_keys=True)
    return _jwks_client


def decode_bearer_token_payload(token: str) -> dict:
    """
    Verify the Bearer JWT and return its claims. Tries local HS256 first when configured, then Clerk RS256.
    Raises HTTPException on failure. Blocking (the JWKS fetch), so call it from a thread.
    """
    if settings.app_env == "local" and settings.local_jwt_secret:
        try:
            return jwt.decode(
                token,
                settings.local_jwt_secret,
                algorithms=["HS256"],
                options={"verify_aud": False, "verify_iss": False, "require": _REQUIRED_CLAIMS},
                leeway=60,
            )
        except jwt.InvalidTokenError as e:
            logger.debug("Local JWT verification failed, trying Clerk validation: %s", e)

    try:
        signing_key = _get_jwks_client().get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=settings.clerk_issuer,
            options={"verify_aud": False, "require": _REQUIRED_CLAIMS},
            leeway=60,
        )
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token has expired.") from None
    except jwt.PyJWKClientConnectionError as e:
        # Clerk's JWKS can't be fetched: a server-side failure, so 500 as the contract describes.
        logger.error("Failed to fetch Clerk JWKS: %s", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication service unavailable.",
        ) from None
    except jwt.PyJWTError as e:
        logger.info("Invalid JWT: %s", e)
        raise _unauthorized("Invalid authentication token.") from None


async def get_auth_context(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
) -> AuthContext:
    """Verify the Bearer token and return who is signed in."""
    if credentials is None:
        raise _unauthorized("Missing Bearer token.")
    payload = await run_in_threadpool(decode_bearer_token_payload, credentials.credentials)
    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise _unauthorized("Invalid authentication token.")
    logger.debug("Authenticated user: %s", user_id)
    return AuthContext(user_id=user_id)


async def get_current_user(ctx: Annotated[AuthContext, Depends(get_auth_context)]) -> str:
    """
    FastAPI dependency: verifies the Clerk JWT Bearer token and returns the user ID.

    Raises HTTPException(401) if the token is missing, invalid, or expired.
    """
    return ctx.user_id
