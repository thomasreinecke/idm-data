# scripts/clear_data.py
import os
import sys
import logging
from sqlalchemy import text
from dotenv import load_dotenv

# Ensure we can import from src
sys.path.append(os.getcwd())
from src.database import get_pg_engine

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("clear-data")

TABLES =[
    "contact_master_v3_dimension_current",
    "contact_method_v3_dimension_current",
    "contact_privacy_preference_v3_dimension_current",
    "location_company_v2_dimension",
    "external_contact_job_role_dimension_current",
    "geography_v3_dimension_current",
    "client_status_type_dimension_current"
]

def clear_data():
    """
    Truncates all synchronized tables in the local Postgres database.
    Useful for resetting the sync process from scratch.
    """
    load_dotenv(override=True)
    engine = get_pg_engine()
    
    try:
        with engine.begin() as conn:
            for table in TABLES:
                logger.info(f"Clearing table {table}...")
                conn.execute(text(f"TRUNCATE TABLE {table} CASCADE;"))
        logger.info("✅ All local data cleared successfully.")
    except Exception as e:
        logger.error(f"❌ Failed to clear data: {e}")

if __name__ == "__main__":
    clear_data()