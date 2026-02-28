# scripts/get_presto_dml.py
import os
import sys
from dotenv import load_dotenv

# Ensure we can import from src
sys.path.append(os.getcwd())

from src.database import get_presto_conn

# List of all tables/views required to reconstruct the "Large Query" result
TABLES = [
    "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_master_v3_dimension_current",
    "epm_marketing_black_2.epm_marketing_black_2_v.EXTERNAL_CONTACT_JOB_ROLE_DIMENSION_current",
    "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_v.geography_v3_dimension_current",
    "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_v.CLIENT_STATUS_TYPE_DIMENSION_current",
    "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_method_v3_dimension_current",
    "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_privacy_preference_v3_dimension_current",
    "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_t.location_company_v2_dimension"
]

def main():
    """
    Connects to Presto and retrieves the schema for each required table or view.
    Handles both Tables and Views to ensure local Postgres schema parity.
    """
    load_dotenv(override=True)
    
    try:
        conn = get_presto_conn()
        cursor = conn.cursor()
        
        print("-- Presto Server-Side Schema Extraction")
        print("-- Generated to ensure high-fidelity Postgres table creation\n")
        
        for table_path in TABLES:
            table_name = table_path.split('.')[-1]
            print(f"-- OBJECT: {table_path}")
            
            try:
                # 1. Try SHOW CREATE TABLE
                cursor.execute(f"SHOW CREATE TABLE {table_path}")
                result = cursor.fetchone()
                print(result[0].strip() + ";")
            except Exception as e:
                err_msg = str(e)
                if "is a view, not a table" in err_msg:
                    try:
                        # 2. Try SHOW CREATE VIEW if it's a view
                        print(f"-- Information: {table_name} is a VIEW. Fetching View Definition...")
                        cursor.execute(f"SHOW CREATE VIEW {table_path}")
                        result = cursor.fetchone()
                        print(f"/* VIEW DEFINITION:\n{result[0].strip()}\n*/")
                    except Exception:
                        pass
                
                # 3. Always provide DESCRIBE-based Table definition for Postgres replication
                # This is what we actually use to build the local storage
                print(f"-- REPLICATION SCHEMA (Postgres Target):")
                try:
                    cursor.execute(f"DESCRIBE {table_path}")
                    columns = cursor.fetchall()
                    
                    print(f"CREATE TABLE {table_name} (")
                    col_lines = []
                    for col in columns:
                        name, ptype = col[0], col[1]
                        # Basic type mapping: Presto -> Postgres
                        pg_type = ptype
                        if ptype == "varchar": pg_type = "varchar"
                        if ptype == "timestamp": pg_type = "timestamp"
                        if ptype == "boolean": pg_type = "boolean"
                        if ptype == "double": pg_type = "double precision"
                        
                        col_lines.append(f"    {name:<40} {pg_type}")
                    
                    print(",\n".join(col_lines))
                    print(");")
                except Exception as desc_e:
                    print(f"-- ERROR: Could not describe {table_path}: {desc_e}")
            
            print(f"-- END OBJECT: {table_path}\n")
            
    except Exception as e:
        print(f"Connection Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()