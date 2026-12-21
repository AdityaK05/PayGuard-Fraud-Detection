import asyncio
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


async def main():
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError(
            "DATABASE_URL environment variable is required. "
            "Never hardcode database credentials in source code."
        )

    target_email = os.environ.get("TARGET_EMAIL", "").strip().lower()
    if not target_email:
        raise RuntimeError("TARGET_EMAIL environment variable is required.")

    raw_prefixes = os.environ.get("TX_PREFIXES", "")
    tx_prefixes = [p.strip() for p in raw_prefixes.split(",") if p.strip()]
    if not tx_prefixes:
        raise RuntimeError(
            "TX_PREFIXES environment variable is required (comma-separated list)."
        )

    engine = create_async_engine(database_url)
    async_session = async_sessionmaker(engine)

    try:
        async with async_session() as session:
            result = await session.execute(
                text("SELECT id FROM users WHERE LOWER(email) = :email"),
                {"email": target_email},
            )
            user_id = result.scalar_one_or_none()

            if not user_id:
                print("User not found.")
                return

            print(f"Found user ID: {user_id}")

            for prefix in tx_prefixes:
                tx_res = await session.execute(
                    text(
                        "SELECT id FROM transactions "
                        "WHERE transaction_id LIKE :pattern AND user_id = :user_id"
                    ),
                    {"pattern": f"{prefix}%", "user_id": user_id},
                )
                tx_ids = [row[0] for row in tx_res.fetchall()]

                for tx_id in tx_ids:
                    print(f"Deleting transaction ID {tx_id} (prefix {prefix})")

                    pred_res = await session.execute(
                        text("SELECT id FROM predictions WHERE transaction_id = :tx_id"),
                        {"tx_id": tx_id},
                    )
                    pred_ids = [row[0] for row in pred_res.fetchall()]

                    for pred_id in pred_ids:
                        await session.execute(
                            text("DELETE FROM risk_scores WHERE prediction_id = :pred_id"),
                            {"pred_id": pred_id},
                        )
                        await session.execute(
                            text("DELETE FROM feedback WHERE prediction_id = :pred_id"),
                            {"pred_id": pred_id},
                        )
                        await session.execute(
                            text("DELETE FROM predictions WHERE id = :pred_id"),
                            {"pred_id": pred_id},
                        )

                    await session.execute(
                        text("DELETE FROM alerts WHERE transaction_id = :tx_id"),
                        {"tx_id": tx_id},
                    )
                    await session.execute(
                        text("DELETE FROM transactions WHERE id = :tx_id"),
                        {"tx_id": tx_id},
                    )

            await session.commit()
            print("Done!")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
