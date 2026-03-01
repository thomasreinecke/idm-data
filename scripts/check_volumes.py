# scripts/check_volumes.py
import os
import sys
import logging
import time
from datetime import datetime, timedelta
from dotenv import load_dotenv
from sqlalchemy import text

# Ensure we can import from src
sys.path.append(os.getcwd())

from src.database import get_presto_conn, get_pg_engine

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("volume-checker")

# Presto Paths
CM_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_master_v3_dimension_current"
JR_PATH = "epm_marketing_black_2.epm_marketing_black_2_v.EXTERNAL_CONTACT_JOB_ROLE_DIMENSION_current"
GEO_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_v.geography_v3_dimension_current"
CS_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_v.CLIENT_STATUS_TYPE_DIMENSION_current"
METHOD_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_method_v3_dimension_current"
PRIVACY_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_privacy_preference_v3_dimension_current"
LOC_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_t.location_company_v2_dimension"

# Display Labels mapped to Local Table Names & Remote Paths
TABLES_TO_CHECK =[
    {
        "label": "Location Company",
        "table_name": "location_company_v2_dimension",
        "remote_path": LOC_PATH,
        "is_heavy": True
    },
    {
        "label": "Contact Master",
        "table_name": "contact_master_v3_dimension_current",
        "remote_path": CM_PATH,
        "is_heavy": True
    },
    {
        "label": "Contact Methods",
        "table_name": "contact_method_v3_dimension_current",
        "remote_path": METHOD_PATH,
        "is_heavy": True
    },
    {
        "label": "Privacy Prefs",
        "table_name": "contact_privacy_preference_v3_dimension_current",
        "remote_path": PRIVACY_PATH,
        "is_heavy": True
    },
    {
        "label": "Job Roles",
        "table_name": "external_contact_job_role_dimension_current",
        "remote_path": JR_PATH,
        "is_heavy": False
    },
    {
        "label": "Geography",
        "table_name": "geography_v3_dimension_current",
        "remote_path": GEO_PATH,
        "is_heavy": False
    },
    {
        "label": "Client Status",
        "table_name": "client_status_type_dimension_current",
        "remote_path": CS_PATH,
        "is_heavy": False
    }
]

def run_presto_count(cursor, sql):
    try:
        cursor.execute(sql)
        return cursor.fetchone()[0]
    except Exception as e:
        return 0

def run_pg_count(engine, table_name):
    try:
        with engine.connect() as conn:
            query = f"SELECT COUNT(*) FROM {table_name}"
            return conn.execute(text(query)).scalar()
    except Exception:
        return 0

def check_volumes():
    """
    Compares strict unfiltered Remote volumes against Local volumes.
    """
    load_dotenv(override=True)
    
    presto_conn = get_presto_conn()
    presto_cursor = presto_conn.cursor()
    pg_engine = get_pg_engine()

    header = f"{'Data Object (Local Table Name)':<65} | {'Remote Total':>15} | {'Local Total':>15} | {'Coverage':>8} | {'ETA'}"
    print("\n" + "="*118)
    print(header)
    print("-" * 118)

    # Estimate throughput based on user report: ~4.2M rows/hour per heavy table
    THROUGHPUT_PER_HOUR = 4200000 

    def get_eta(target, local, is_heavy):
        if not is_heavy: return "DONE"
        if not isinstance(target, int) or target <= 0 or local >= target: return "DONE"
        
        remaining = target - local
        hours_left = remaining / THROUGHPUT_PER_HOUR
        if hours_left > 100: return "Unknown"
        
        eta_time = datetime.now() + timedelta(hours=hours_left)
        return f"{hours_left:.1f}h ({eta_time.strftime('%H:%M')})"

    # Iterate and print all tables
    for item in TABLES_TO_CHECK:
        display_name = f"{item['label']} ({item['table_name']})"
        
        remote_count = run_presto_count(presto_cursor, f"SELECT COUNT(*) FROM {item['remote_path']}")
        local_count = run_pg_count(pg_engine, item['table_name'])
        
        cov_pct = "0.0%"
        if isinstance(remote_count, int) and remote_count > 0:
            cov_pct = f"{(local_count / remote_count) * 100:.1f}%"
            
        eta_str = get_eta(remote_count, local_count, item['is_heavy'])
        
        print(f"{display_name:<65} | {remote_count:>15,} | {local_count:>15,} | {cov_pct:>8} | {eta_str}")

    print("="*118)
    print(f"\n💡 Based on current throughput, heavy tables evaluate at {THROUGHPUT_PER_HOUR:,} rows/hour per thread.\n")

    presto_conn.close()

if __name__ == "__main__":
    check_volumes()