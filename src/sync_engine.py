# src/sync_engine.py
import os
import logging
import traceback
import concurrent.futures
from datetime import datetime
from sqlalchemy import text
from psycopg2.extras import execute_values
from .database import get_pg_engine, get_presto_conn
from .models import Base

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("sync-engine")

# Centralized Presto Paths
CM_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_master_v3_dimension_current"
LOC_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_t.location_company_v2_dimension"
JR_PATH = "epm_marketing_black_2.epm_marketing_black_2_v.EXTERNAL_CONTACT_JOB_ROLE_DIMENSION_current"
GEO_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_v.geography_v3_dimension_current"
CS_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_v.CLIENT_STATUS_TYPE_DIMENSION_current"
METHOD_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_method_v3_dimension_current"
PRIVACY_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_privacy_preference_v3_dimension_current"

class SyncEngine:
    def __init__(self):
        self.pg_engine = get_pg_engine()
        Base.metadata.create_all(self.pg_engine)
        self.batch_size = int(os.getenv("BATCH_SIZE", 50000))
        self.max_workers = int(os.getenv("MAX_WORKERS", 3))
        self.use_filtering = os.getenv("USE_FILTERING", "false").lower() in ("true", "1", "yes")

    def get_last_timestamp(self, table_name, ts_col):
        """Fetch the max timestamp to enable daily diff synchronization."""
        with self.pg_engine.connect() as conn:
            result = conn.execute(text(f"SELECT MAX({ts_col}) FROM {table_name}")).scalar()
            return result or datetime(1900, 1, 1)

    def upsert_batch(self, table_name, pk_col, columns, rows):
        """Upserts a batch of rows efficiently using Postgres ON CONFLICT DO UPDATE."""
        if not rows:
            return
            
        # Deduplicate rows by primary key to prevent Postgres CardinalityViolation
        pk_idx = columns.index(pk_col.lower())
        deduped_dict = {}
        for row in rows:
            deduped_dict[row[pk_idx]] = row
            
        deduped_rows = list(deduped_dict.values())
            
        col_names = ",".join(columns)
        update_cols = ",".join([f"{col}=EXCLUDED.{col}" for col in columns if col != pk_col.lower()])
        query = f"""
            INSERT INTO {table_name} ({col_names}) VALUES %s 
            ON CONFLICT ({pk_col.lower()}) DO UPDATE SET {update_cols}
        """
        
        # Use connection pool for thread safety during concurrent inserts
        raw_conn = self.pg_engine.raw_connection()
        try:
            with raw_conn.cursor() as pg_cursor:
                execute_values(pg_cursor, query, deduped_rows)
            raw_conn.commit()
        finally:
            raw_conn.close()

    def sync_full_table(self, local_table, remote_table, pk_col):
        """Syncs tiny reference tables fully by truncating and re-inserting."""
        logger.info(f"Starting FULL sync for {local_table}...")
        
        # Dedicated connection for thread safety
        presto_conn = get_presto_conn()
        try:
            cursor = presto_conn.cursor()
            
            with self.pg_engine.begin() as conn:
                conn.execute(text(f"TRUNCATE TABLE {local_table} RESTART IDENTITY CASCADE;"))
                
            cursor.execute(f"SELECT * FROM {remote_table}")
            columns =[desc[0].lower() for desc in cursor.description]
            rows = cursor.fetchall()
            
            self.upsert_batch(local_table, pk_col, columns, rows)
            logger.info(f"✅ Synced {len(rows)} records into {local_table} fully.")
        finally:
            presto_conn.close()

    def sync_incremental_table(self, local_table, remote_table, pk_col, ts_col, extra_joins="", extra_where=""):
        """Iteratively syncs heavy tables fetching only updated records using keyset pagination."""
        last_ts = self.get_last_timestamp(local_table, ts_col)
        logger.info(f"Starting INCREMENTAL sync for {local_table} from {last_ts}...")
        
        page_ts = last_ts
        page_pk = -1
        total_synced = 0
        
        # Dedicated connection for thread safety
        presto_conn = get_presto_conn()
        try:
            cursor = presto_conn.cursor()

            while True:
                ts_str = page_ts.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                
                fetch_sql = f"""
                    SELECT t.*
                    FROM {remote_table} AS t
                    {extra_joins}
                    WHERE (
                        t.{ts_col} > TIMESTAMP '{ts_str}'
                        OR (t.{ts_col} = TIMESTAMP '{ts_str}' AND t.{pk_col} > {page_pk})
                    )
                    {extra_where}
                    ORDER BY t.{ts_col} ASC, t.{pk_col} ASC
                    LIMIT {self.batch_size}
                """
                
                cursor.execute(fetch_sql)
                columns = [desc[0].lower() for desc in cursor.description]
                rows = cursor.fetchall()

                if not rows:
                    break

                self.upsert_batch(local_table, pk_col, columns, rows)
                
                ts_idx = columns.index(ts_col.lower())
                pk_idx = columns.index(pk_col.lower())
                
                last_row = rows[-1]
                page_ts_str = last_row[ts_idx]
                page_pk = last_row[pk_idx]

                if page_ts_str:
                    fmt = "%Y-%m-%d %H:%M:%S.%f" if '.' in str(page_ts_str) else "%Y-%m-%d %H:%M:%S"
                    page_ts = datetime.strptime(str(page_ts_str), fmt)

                total_synced += len(rows)
                logger.info(f"Synced {len(rows)} records. Total {local_table}: {total_synced}. Last TS: {page_ts}")

            logger.info(f"✅ Incremental sync for {local_table} complete. Total: {total_synced}.")
        finally:
            presto_conn.close()

    def run(self):
        # 1. Sync Tiny Reference Tables sequentially
        self.sync_full_table("external_contact_job_role_dimension_current", JR_PATH, "surrogate_key")
        self.sync_full_table("geography_v3_dimension_current", GEO_PATH, "surrogate_key")
        self.sync_full_table("client_status_type_dimension_current", CS_PATH, "client_status_type_key")

        # 2. Build sync configuration dynamically based on USE_FILTERING
        cm_joins = f"INNER JOIN {LOC_PATH} AS loc ON loc.LOCATION_COMPANY_CODE = t.LOCATION_COMPANY_ID" if self.use_filtering else ""
        cm_where = "AND t.deleted = FALSE AND loc.SK_TOTAL_ADDRESSABLE_MARKET_INDICATOR = 1" if self.use_filtering else ""

        method_joins = f"""
            INNER JOIN {CM_PATH} AS cm ON t.contact_master_key = cm.contact_master_key
            INNER JOIN {LOC_PATH} AS loc ON loc.LOCATION_COMPANY_CODE = cm.LOCATION_COMPANY_ID
        """ if self.use_filtering else ""
        method_where = """
            AND loc.SK_TOTAL_ADDRESSABLE_MARKET_INDICATOR = 1
            AND t.contact_method_type_description IN ('Primary Business Email', 'WORK', 'CELL')
        """ if self.use_filtering else ""

        privacy_joins = f"""
            INNER JOIN {METHOD_PATH} AS m ON t.contact_method_key = m.contact_method_key
            INNER JOIN {CM_PATH} AS cm ON m.contact_master_key = cm.contact_master_key
            INNER JOIN {LOC_PATH} AS loc ON loc.LOCATION_COMPANY_CODE = cm.LOCATION_COMPANY_ID
        """ if self.use_filtering else ""
        privacy_where = """
            AND loc.SK_TOTAL_ADDRESSABLE_MARKET_INDICATOR = 1
            AND m.contact_method_type_description IN ('Primary Business Email', 'WORK', 'CELL')
        """ if self.use_filtering else ""

        logger.info(f"Launching parallel heavy table syncs using {self.max_workers} threads. (Filtering enabled: {self.use_filtering})")
        
        heavy_tasks =[
            ("contact_master_v3_dimension_current", CM_PATH, "contact_master_key", "update_timestamp", cm_joins, cm_where),
            ("contact_method_v3_dimension_current", METHOD_PATH, "contact_method_key", "modified_timestamp", method_joins, method_where),
            ("contact_privacy_preference_v3_dimension_current", PRIVACY_PATH, "privacy_preference_key", "modified_timestamp", privacy_joins, privacy_where)
        ]

        # 3. Parallelize incremental syncing
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures =[
                executor.submit(self.sync_incremental_table, *task) 
                for task in heavy_tasks
            ]
            
            for future in concurrent.futures.as_completed(futures):
                try:
                    future.result()
                except Exception as e:
                    logger.error("A parallel sync task encountered a fatal error.")
                    traceback.print_exc()
                    raise e

        logger.info("🎉 All synchronization tasks completed successfully.")