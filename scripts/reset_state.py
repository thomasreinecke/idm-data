# scripts/reset_state.py
import os
import sys
import logging
from sqlalchemy import text
from dotenv import load_dotenv

# Ensure we can import from src
sys.path.append(os.getcwd())
from src.database import get_pg_engine

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("reset-state")

def reset_state():
    """
    Truncates the sync_state table to force the engine to sweep the database 
    from the beginning using the new audit_timestamp configuration.
    It does NOT delete your existing data.
    """
    load_dotenv(override=True)
    engine = get_pg_engine()
    
    try:
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE TABLE sync_state;"))
        logger.info("✅ Sync State reset successfully.")
        logger.info("   The engine will now perform a full sweep from 1900-01-01.")
        logger.info("   Existing records will be cleanly upserted with zero data loss.")
    except Exception as e:
        logger.error(f"❌ Failed to reset sync state: {e}")

if __name__ == "__main__":
    reset_state()