import asyncio
import os
import secrets

from sqlalchemy import select

from src.core.database import async_session_factory
from src.core.models import Admin, User
from src.core.security import hash_password


async def seed():
    async with async_session_factory() as session:
        stmt = select(User).where(User.email == "admin@payguard.ai")
        result = await session.execute(stmt)
        user = result.scalars().first()

        if not user:
            seed_password = os.environ.get("ADMIN_SEED_PASSWORD")
            generated = False
            if not seed_password:
                seed_password = secrets.token_urlsafe(16)
                generated = True

            print("Seeding admin@payguard.ai...")
            user = User(
                email="admin@payguard.ai",
                name="Admin User",
                password_hash=hash_password(seed_password),
                role="admin",
            )
            session.add(user)
            await session.flush()

            admin = Admin(user_id=user.id)
            session.add(admin)
            await session.commit()
            print("Successfully seeded admin user!")
            if generated:
                print(
                    f"Generated one-time admin password (save it securely): {seed_password}"
                )
        else:
            print("Admin user already exists.")


if __name__ == "__main__":
    asyncio.run(seed())
