"""
PayGuard Backend – Auth Service
================================
Business logic for user registration, authentication, token rotation,
and session revocation.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.core.models import Session, User
from src.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    hash_token,
    verify_password,
    verify_refresh_token,
)

settings = get_settings()


class AuthService:
    """Authentication business logic."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def register(
        self,
        email: str,
        name: str,
        password: str,
    ) -> tuple[User, dict]:
        """
        Register a new user. Always assigns role='user' server-side.

        Returns:
            Tuple of (User, token_dict).

        Raises:
            ValueError if email already exists.
        """
        normalized_email = email.lower().strip()

        # Check if email is taken
        result = await self.db.execute(
            select(User).where(User.email == normalized_email)
        )
        if result.scalar_one_or_none():
            raise ValueError("An account with this email already exists")

        # Create user (privilege escalation fix: always force role="user")
        user = User(
            email=normalized_email,
            name=name.strip(),
            password_hash=hash_password(password),
            role="user",
        )
        self.db.add(user)
        await self.db.flush()  # Get the ID without committing

        # Generate tokens and store hashed session
        tokens = self._create_tokens(user)
        await self._create_session(user.id, tokens["access_token"], tokens["refresh_token"])

        return user, tokens

    async def login(self, email: str, password: str) -> tuple[User, dict]:
        """
        Authenticate a user with email and password.

        Returns:
            Tuple of (User, token_dict).

        Raises:
            ValueError if credentials are invalid.
        """
        normalized_email = email.lower().strip()

        result = await self.db.execute(
            select(User).where(User.email == normalized_email)
        )
        user = result.scalar_one_or_none()

        if user is None or not verify_password(password, user.password_hash):
            raise ValueError("Invalid email or password")

        if not user.is_active:
            raise ValueError("Account has been deactivated")

        tokens = self._create_tokens(user)
        await self._create_session(user.id, tokens["access_token"], tokens["refresh_token"])

        return user, tokens

    async def refresh(self, refresh_token: str) -> dict:
        """
        Refresh an access token using a valid, active refresh token.
        Rotates the session: revokes old session and inserts a new active one.

        Returns:
            New token pair.

        Raises:
            ValueError if refresh token is invalid, expired, revoked, or reused.
        """
        payload = verify_refresh_token(refresh_token)
        if payload is None:
            raise ValueError("Invalid or expired refresh token")

        user_id = payload.get("sub")
        try:
            parsed_user_id = int(user_id)
        except (ValueError, TypeError):
            raise ValueError("Invalid refresh token")

        hashed_refresh = hash_token(refresh_token)
        sess_result = await self.db.execute(
            select(Session).where(
                Session.refresh_token == hashed_refresh,
                Session.is_active == True,  # noqa: E712
            )
        )
        existing_session = sess_result.scalar_one_or_none()
        if existing_session is None:
            raise ValueError("Refresh token has been revoked or already used")

        result = await self.db.execute(select(User).where(User.id == parsed_user_id))
        user = result.scalar_one_or_none()

        if user is None or not user.is_active:
            existing_session.is_active = False
            raise ValueError("User not found or deactivated")

        # Rotate session: revoke old session and create a new active session
        existing_session.is_active = False
        tokens = self._create_tokens(user)
        await self._create_session(user.id, tokens["access_token"], tokens["refresh_token"])

        return tokens

    async def logout(
        self,
        refresh_token: Optional[str] = None,
        access_token: Optional[str] = None,
    ) -> int:
        """
        Revoke matching active session(s) for the provided access/refresh tokens.
        """
        conditions = []
        if refresh_token:
            conditions.append(Session.refresh_token == hash_token(refresh_token))
        if access_token:
            conditions.append(Session.token == hash_token(access_token))

        if not conditions:
            return 0

        result = await self.db.execute(
            select(Session).where(
                Session.is_active == True,  # noqa: E712
                or_(*conditions),
            )
        )
        sessions = result.scalars().all()
        for sess in sessions:
            sess.is_active = False

        return len(sessions)

    # ── Private helpers ──────────────────────────────────────────

    @staticmethod
    def _create_tokens(user: User) -> dict:
        """Generate access and refresh token pair."""
        token_data = {"sub": str(user.id), "role": user.role, "email": user.email}
        access_token = create_access_token(token_data)
        refresh_token_ = create_refresh_token(token_data)

        return {
            "access_token": access_token,
            "refresh_token": refresh_token_,
            "token_type": "bearer",
            "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        }

    async def _create_session(
        self,
        user_id: int,
        access_token: str,
        refresh_token: str,
    ) -> None:
        """Store hashed session tokens in the database (never plaintext JWTs)."""
        session = Session(
            user_id=user_id,
            token=hash_token(access_token),
            refresh_token=hash_token(refresh_token),
            expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
                days=settings.REFRESH_TOKEN_EXPIRE_DAYS
            ),
            is_active=True,
        )
        self.db.add(session)
