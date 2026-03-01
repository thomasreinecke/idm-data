# scripts/analyze_timestamps.py
import os
import sys
import logging
from dotenv import load_dotenv

# Ensure we can import from src
sys.path.append(os.getcwd())

from src.database import get_presto_conn

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("timestamp-analyzer")

# Presto Paths
CM_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_master_v3_dimension_current"
METHOD_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_method_v3_dimension_current"
PRIVACY_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_privacy_preference_v3_dimension_current"
LOC_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_t.location_company_v2_dimension"

TABLES_TO_ANALYZE = {
    "Contact Master": {
        "path": CM_PATH,
        "columns":[
            "update_timestamp",
            "create_timestamp",
            "source_modified_timestamp",
            "audit_timestamp"
        ]
    },
    "Contact Methods": {
        "path": METHOD_PATH,
        "columns":[
            "modified_timestamp",
            "contact_method_create_timestamp",
            "source_modified_timestamp",
            "audit_timestamp"
        ]
    },
    "Privacy Prefs": {
        "path": PRIVACY_PATH,
        "columns":[
            "modified_timestamp",
            "source_update_timestamp",
            "preference_effective_timestamp",
            "audit_timestamp"
        ]
    },
    "Location Company": {
        "path": LOC_PATH,
        "columns":[
            "last_updated_on",
            "created_date",
            "audit_timestamp"
        ]
    }
}

def analyze():
    load_dotenv(override=True)
    
    conn = get_presto_conn()
    cursor = conn.cursor()

    print("\n" + "="*110)
    print(f"{'Table':<20} | {'Column Name':<35} | {'NULL Count':>12} | {'MIN Timestamp':>18} | {'MAX Timestamp':>18}")
    print("-" * 110)

    for table_name, config in TABLES_TO_ANALYZE.items():
        path = config["path"]
        
        # Get total count first for context
        try:
            cursor.execute(f"SELECT COUNT(*) FROM {path}")
            total_rows = cursor.fetchone()[0]
            print(f"[{table_name}] Total Rows: {total_rows:,}")
        except Exception as e:
            print(f"[{table_name}] Error fetching total rows: {e}")
            continue

        for col in config["columns"]:
            query = f"""
                SELECT 
                    SUM(CASE WHEN {col} IS NULL THEN 1 ELSE 0 END) as null_count,
                    MIN({col}) as min_ts,
                    MAX({col}) as max_ts
                FROM {path}
            """
            try:
                cursor.execute(query)
                row = cursor.fetchone()
                null_count = row[0] or 0
                min_ts = str(row[1])[:19] if row[1] else "N/A"
                max_ts = str(row[2])[:19] if row[2] else "N/A"
                
                # Highlight columns that have 0 NULLs (ideal for keyset pagination)
                null_str = f"{null_count:,}"
                if null_count == 0:
                    null_str = "0 (PERFECT)"
                elif null_count == total_rows:
                    null_str = "ALL NULL"

                print(f"{'':<20} | {col:<35} | {null_str:>12} | {min_ts:>18} | {max_ts:>18}")
            except Exception as e:
                print(f"{'':<20} | {col:<35} | ERROR: {str(e)[:40]}")
        
        print("-" * 110)

    conn.close()

if __name__ == "__main__":
    analyze()