"""
PayGuard Backend – Auth Router
================================
API endpoints for authentication: register, login, refresh, logout.
"""

from typing import Annotated, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from src.auth.schemas import (
    AuthResponse,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from src.auth.service import AuthService
from src.core.database import get_db
from src.core.security import limiter

router = APIRouter(prefix="/auth", tags=["Authentication"])
optional_bearer = HTTPBearer(auto_error=False)


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user",
)
@limiter.limit("10/minute")
async def register(
    request: Request,
    body: RegisterRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Create a new standard user account and return JWT tokens.
    Role is always assigned as `user` server-side.
    """
    service = AuthService(db)
    try:
        user, tokens = await service.register(
            email=body.email,
            name=body.name,
            password=body.password,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))

    return AuthResponse(
        user=UserResponse.model_validate(user),
        tokens=TokenResponse(**tokens),
    )


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Authenticate and obtain tokens",
)
@limiter.limit("5/minute")
async def login(
    request: Request,
    body: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Authenticate with email and password. Returns JWT access + refresh tokens."""
    service = AuthService(db)
    try:
        user, tokens = await service.login(email=body.email, password=body.password)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))

    return AuthResponse(
        user=UserResponse.model_validate(user),
        tokens=TokenResponse(**tokens),
    )


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Refresh access token",
)
@limiter.limit("20/minute")
async def refresh(
    request: Request,
    body: RefreshRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Exchange a valid refresh token for a new rotated access + refresh token pair."""
    service = AuthService(db)
    try:
        tokens = await service.refresh(refresh_token=body.refresh_token)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))

    return TokenResponse(**tokens)


@router.post(
    "/logout",
    summary="Revoke active session tokens",
)
async def logout(
    db: Annotated[AsyncSession, Depends(get_db)],
    body: Optional[LogoutRequest] = Body(default=None),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(optional_bearer),
):
    """Revoke matching active session(s) by refresh token and/or Bearer access token."""
    service = AuthService(db)
    refresh_token = body.refresh_token if body else None
    access_token = credentials.credentials if credentials else None

    revoked = await service.logout(
        refresh_token=refresh_token,
        access_token=access_token,
    )
    return {"status": "logged_out", "revoked_sessions": revoked}
