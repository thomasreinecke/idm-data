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
LOC_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_t.location_company_v2_dimension"
JR_PATH = "epm_marketing_black_2.epm_marketing_black_2_v.EXTERNAL_CONTACT_JOB_ROLE_DIMENSION_current"
GEO_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_v.geography_v3_dimension_current"
CS_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_v.CLIENT_STATUS_TYPE_DIMENSION_current"
METHOD_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_method_v3_dimension_current"
PRIVACY_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_privacy_preference_v3_dimension_current"

# Local Table Mapping
LOCAL_TABLES = {
    "Contact Master": "contact_master_v3_dimension_current",
    "Contact Methods": "contact_method_v3_dimension_current",
    "Privacy Prefs": "contact_privacy_preference_v3_dimension_current",
    "Job Roles": "external_contact_job_role_dimension_current",
    "Geography": "geography_v3_dimension_current",
    "Client Status": "client_status_type_dimension_current"
}

def run_presto_count(cursor, sql):
    try:
        cursor.execute(sql)
        return cursor.fetchone()[0]
    except Exception as e:
        return f"Err: {str(e)[:10]}"

def run_pg_count(engine, table_name):
    try:
        with engine.connect() as conn:
            query = f"SELECT COUNT(*) FROM {table_name}"
            return conn.execute(text(query)).scalar()
    except Exception:
        return 0

def check_volumes():
    """
    Compares Remote (Presto) volumes against Local (Postgres) sync state.
    Calculates Estimated Time of Arrival (ETA) based on current throughput.
    """
    load_dotenv(override=True)
    
    use_filtering = os.getenv("USE_FILTERING", "false").lower() in ("true", "1", "yes")
    
    start_time = time.time()
    presto_conn = get_presto_conn()
    presto_cursor = presto_conn.cursor()
    pg_engine = get_pg_engine()

    header = f"{'Data Object':<20} | {'Rem. (Filt.)' if use_filtering else 'Rem. (Raw)':>12} | {'Local (PG)':>12} | {'Coverage':>8} | {'ETA'}"
    print("\n" + "="*95)
    print(header)
    print("-" * 95)

    # Estimate throughput based on user report: ~4.2M rows/hour per heavy table
    THROUGHPUT_PER_HOUR = 4200000 

    def get_eta(target, local):
        if not isinstance(target, int) or target <= 0 or local >= target:
            return "DONE"
        remaining = target - local
        hours_left = remaining / THROUGHPUT_PER_HOUR
        if hours_left > 100: return "Unknown"
        
        eta_time = datetime.now() + timedelta(hours=hours_left)
        return f"{hours_left:.1f}h ({eta_time.strftime('%H:%M')})"

    # 1. Contact Master
    raw_cm = run_presto_count(presto_cursor, f"SELECT COUNT(*) FROM {CM_PATH}")
    tam_cm = run_presto_count(presto_cursor, f"""
        SELECT COUNT(*) FROM {CM_PATH} AS cm
        INNER JOIN {LOC_PATH} AS loc ON loc.LOCATION_COMPANY_CODE = cm.LOCATION_COMPANY_ID
        WHERE loc.SK_TOTAL_ADDRESSABLE_MARKET_INDICATOR = 1
    """)
    loc_cm = run_pg_count(pg_engine, LOCAL_TABLES["Contact Master"])
    target_cm = tam_cm if use_filtering else raw_cm
    cov_cm = f"{(loc_cm / target_cm) * 100:.1f}%" if target_cm > 0 else "0.0%"
    print(f"{'Contact Master':<20} | {target_cm:>12,} | {loc_cm:>12,} | {cov_cm:>8} | {get_eta(target_cm, loc_cm)}")

    # 2. Contact Methods
    raw_m = run_presto_count(presto_cursor, f"SELECT COUNT(*) FROM {METHOD_PATH}")
    tam_m = run_presto_count(presto_cursor, f"""
        SELECT COUNT(*) FROM {METHOD_PATH} AS m
        INNER JOIN {CM_PATH} AS cm ON m.contact_master_key = cm.contact_master_key
        INNER JOIN {LOC_PATH} AS loc ON loc.LOCATION_COMPANY_CODE = cm.LOCATION_COMPANY_ID
        WHERE loc.SK_TOTAL_ADDRESSABLE_MARKET_INDICATOR = 1
          AND m.contact_method_type_description IN ('Primary Business Email', 'WORK', 'CELL')
    """)
    loc_m = run_pg_count(pg_engine, LOCAL_TABLES["Contact Methods"])
    target_m = tam_m if use_filtering else raw_m
    cov_m = f"{(loc_m / target_m) * 100:.1f}%" if target_m > 0 else "0.0%"
    print(f"{'Contact Methods':<20} | {target_m:>12,} | {loc_m:>12,} | {cov_m:>8} | {get_eta(target_m, loc_m)}")

    # 3. Privacy Preferences
    raw_p = run_presto_count(presto_cursor, f"SELECT COUNT(*) FROM {PRIVACY_PATH}")
    tam_p = run_presto_count(presto_cursor, f"""
        SELECT COUNT(*) FROM {PRIVACY_PATH} AS p
        INNER JOIN {METHOD_PATH} AS m ON p.contact_method_key = m.contact_method_key
        INNER JOIN {CM_PATH} AS cm ON m.contact_master_key = cm.contact_master_key
        INNER JOIN {LOC_PATH} AS loc ON loc.LOCATION_COMPANY_CODE = cm.LOCATION_COMPANY_ID
        WHERE loc.SK_TOTAL_ADDRESSABLE_MARKET_INDICATOR = 1
          AND m.contact_method_type_description IN ('Primary Business Email', 'WORK', 'CELL')
    """)
    loc_p = run_pg_count(pg_engine, LOCAL_TABLES["Privacy Prefs"])
    target_p = tam_p if use_filtering else raw_p
    cov_p = f"{(loc_p / target_p) * 100:.1f}%" if target_p > 0 else "0.0%"
    print(f"{'Privacy Prefs':<20} | {target_p:>12,} | {loc_p:>12,} | {cov_p:>8} | {get_eta(target_p, loc_p)}")

    print("-" * 95)

    # 4. Tiny Dimensions
    for label in["Job Roles", "Geography", "Client Status"]:
        remote_path = {"Job Roles": JR_PATH, "Geography": GEO_PATH, "Client Status": CS_PATH}[label]
        raw_dim = run_presto_count(presto_cursor, f"SELECT COUNT(*) FROM {remote_path}")
        loc_dim = run_pg_count(pg_engine, LOCAL_TABLES[label])
        cov_dim = f"{(loc_dim / raw_dim) * 100:.1f}%" if raw_dim > 0 else "0.0%"
        print(f"{label:<20} | {raw_dim:>12,} | {loc_dim:>12,} | {cov_dim:>8} | DONE")

    print("-" * 95)

    # 5. Final Result Comparison (The Large Query)
    presto_final = run_presto_count(presto_cursor, f"""
        SELECT COUNT(cm_current.contact_master_key)
        FROM {CM_PATH} AS cm_current
        LEFT JOIN {LOC_PATH} AS loc ON loc.LOCATION_COMPANY_CODE = cm_current.LOCATION_COMPANY_ID
        LEFT JOIN {JR_PATH} AS job_role ON cm_current.job_role_key = job_role.surrogate_key
        LEFT JOIN {GEO_PATH} AS geo_country_dim ON geo_country_dim.surrogate_key = cm_current.iso_country_key
        WHERE cm_current.deleted = FALSE
          AND loc.SK_TOTAL_ADDRESSABLE_MARKET_INDICATOR = 1
          AND job_role.persona IS NOT NULL
          AND NULLIF(TRIM(job_role.persona), '') IS NOT NULL
          AND job_role.persona NOT IN ('unknown', 'No Persona-Role mapping')
          AND geo_country_dim.code IS NOT NULL
          AND cm_current.ISO_COUNTRY_KEY <> -1
    """)
    loc_final = run_pg_count(pg_engine, "v_marketo_sync_target")
    cov_final = f"{(loc_final / presto_final) * 100:.1f}%" if presto_final > 0 else "0.0%"
    print(f"{'FINAL RESULT SET':<20} | {presto_final:>12,} | {loc_final:>12,} | {cov_final:>8} | See Heavies")
    print("="*95)
    
    print(f"\n💡 Based on current throughput, the sync evaluates at {THROUGHPUT_PER_HOUR:,} rows/hour per thread.\n")

    presto_conn.close()

if __name__ == "__main__":
    check_volumes()