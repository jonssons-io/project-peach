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
    """
    Verified JWT principal.

    `user_id` is the Clerk user id (`sub`). `org_id` and `org_role` are the session's active Clerk
    organization (the household) and the user's role in it, or None when no organization is active.
    """

    user_id: str
    org_id: str | None = None
    org_role: str | None = None


@dataclass(frozen=True)
class ActiveOrganization:
    """The active Clerk organization (the household) of a verified session token."""

    org_id: str
    user_id: str
    role: str | None


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _forbidden(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def _active_organization_claims(payload: dict) -> tuple[str | None, str | None]:
    """
    The active organization's id and role from a version 2 Clerk session token.

    Version 2 tokens (`"v": 2`) carry the active organization in the `o` claim: `o.id` is the organization id
    and `o.rol` the user's role without the `org:` prefix (`admin`). `o` is absent when no organization is
    active. Version 1's top-level `org_id` is not read: Clerk deprecated it, and the peach instances issue v2.
    """
    org = payload.get("o")
    if not isinstance(org, dict):
        if "org_id" in payload:
            logger.warning("Session token has v1 organization claims; switch the Clerk instance to v2 tokens.")
        return None, None
    org_id = org.get("id")
    role = org.get("rol")
    if not isinstance(org_id, str) or not org_id:
        return None, None
    return org_id, role if isinstance(role, str) and role else None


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


async def auth_context_from_token(token: str) -> AuthContext:
    """Verify a session token and return who is signed in. HTTPException 401, or 500 if Clerk is unreachable."""
    payload = await run_in_threadpool(decode_bearer_token_payload, token)
    user_id = payload.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise _unauthorized("Invalid authentication token.")
    org_id, org_role = _active_organization_claims(payload)
    logger.debug("Authenticated user: %s (organization %s)", user_id, org_id)
    return AuthContext(user_id=user_id, org_id=org_id, org_role=org_role)


async def get_auth_context(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)],
) -> AuthContext:
    """Verify the Bearer token and return who is signed in."""
    if credentials is None:
        raise _unauthorized("Missing Bearer token.")
    return await auth_context_from_token(credentials.credentials)


async def get_current_user(ctx: Annotated[AuthContext, Depends(get_auth_context)]) -> str:
    """
    FastAPI dependency: verifies the Clerk JWT Bearer token and returns the user ID.

    Raises HTTPException(401) if the token is missing, invalid, or expired.
    """
    return ctx.user_id


async def get_active_organization(ctx: Annotated[AuthContext, Depends(get_auth_context)]) -> ActiveOrganization:
    """
    FastAPI dependency: the signed-in user's active organization (the household).

    Raises HTTPException(401) for a missing or invalid token, and HTTPException(403) when the token is valid
    but no organization is active.
    """
    if ctx.org_id is None:
        raise _forbidden("No active household. Select or create a household first.")
    return ActiveOrganization(org_id=ctx.org_id, user_id=ctx.user_id, role=ctx.org_role)
