# src/sync_engine.py
import os
import logging
import traceback
import concurrent.futures
from datetime import datetime, timedelta
from sqlalchemy import text
from psycopg2.extras import execute_values
from .database import get_pg_engine, get_presto_conn
from .models import Base

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("sync-engine")

# Centralized Presto Paths
CM_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_master_v3_dimension_current"
JR_PATH = "epm_marketing_black_2.epm_marketing_black_2_v.EXTERNAL_CONTACT_JOB_ROLE_DIMENSION_current"
GEO_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_v.geography_v3_dimension_current"
CS_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_v.CLIENT_STATUS_TYPE_DIMENSION_current"
METHOD_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_method_v3_dimension_current"
PRIVACY_PATH = "epm_enterprise_sensitive_dimensions_black_2.epm_enterprise_sensitive_dimensions_black_2_v.contact_privacy_preference_v3_dimension_current"
LOC_PATH = "epm_enterprise_dimensions_black_2.epm_enterprise_dimensions_black_2_t.location_company_v2_dimension"

class SyncEngine:
    def __init__(self):
        self.pg_engine = get_pg_engine()
        # Ensures sync_state table is created
        Base.metadata.create_all(self.pg_engine)
        self.batch_size = int(os.getenv("BATCH_SIZE", 50000))
        self.max_workers = int(os.getenv("MAX_WORKERS", 4))

    def get_sync_state(self, table_name):
        """Fetches the pagination cursor and applies a 1-hour overlap to catch late-arriving data."""
        with self.pg_engine.connect() as conn:
            query = text("SELECT last_ts, last_pk FROM sync_state WHERE table_name = :t")
            result = conn.execute(query, {"t": table_name}).fetchone()
            if result:
                last_ts = result[0]
                # If we are at the default start time, don't rewind
                if last_ts <= datetime(1900, 1, 1):
                    return datetime(1900, 1, 1), -1
                
                # Rewind 1 hour to guarantee we don't miss delayed transactions
                # Reset PK to -1 because we are stepping back in time
                rewind_ts = last_ts - timedelta(hours=1)
                logger.info(f"[{table_name}] Resuming. Rewinding cursor by 1 hour to {rewind_ts} to catch late arrivals.")
                return rewind_ts, -1
            
            return datetime(1900, 1, 1), -1

    def save_sync_state(self, table_name, last_ts, last_pk):
        """Saves the exact cursor so we can resume flawlessly if interrupted."""
        query = text("""
            INSERT INTO sync_state (table_name, last_ts, last_pk)
            VALUES (:t, :ts, :pk)
            ON CONFLICT (table_name) DO UPDATE 
            SET last_ts = EXCLUDED.last_ts, last_pk = EXCLUDED.last_pk
        """)
        with self.pg_engine.begin() as conn:
            conn.execute(query, {"t": table_name, "ts": last_ts, "pk": last_pk})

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

    def sync_incremental_table(self, local_table, remote_table, pk_col, ts_col):
        """Iteratively syncs tables reliably using the perfect audit_timestamp."""
        page_ts, page_pk = self.get_sync_state(local_table)
        logger.info(f"Starting INCREMENTAL sync for {local_table} from TS: {page_ts}, PK: {page_pk}")
        
        total_synced = 0
        presto_conn = get_presto_conn()
        
        try:
            cursor = presto_conn.cursor()

            while True:
                ts_str = page_ts.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                
                # Pure, fast keyset pagination. No COALESCE needed because audit_timestamp has 0 NULLs.
                fetch_sql = f"""
                    SELECT t.*
                    FROM {remote_table} AS t
                    WHERE (
                        t.{ts_col} > TIMESTAMP '{ts_str}'
                        OR (t.{ts_col} = TIMESTAMP '{ts_str}' AND t.{pk_col} > {page_pk})
                    )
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
                raw_ts = last_row[ts_idx]
                page_pk = last_row[pk_idx]

                fmt = "%Y-%m-%d %H:%M:%S.%f" if '.' in str(raw_ts) else "%Y-%m-%d %H:%M:%S"
                page_ts = datetime.strptime(str(raw_ts), fmt)

                # Persist the state so we can resume if interrupted
                self.save_sync_state(local_table, page_ts, page_pk)

                total_synced += len(rows)
                logger.info(f"Synced {len(rows)} records. Total {local_table}: {total_synced}. Cursor -> TS: {page_ts}, PK: {page_pk}")

            logger.info(f"✅ Incremental sync for {local_table} complete. Total: {total_synced}.")
        finally:
            presto_conn.close()

    def run(self):
        # 1. Sync Tiny Reference Tables sequentially
        self.sync_full_table("external_contact_job_role_dimension_current", JR_PATH, "surrogate_key")
        self.sync_full_table("geography_v3_dimension_current", GEO_PATH, "surrogate_key")
        self.sync_full_table("client_status_type_dimension_current", CS_PATH, "client_status_type_key")

        logger.info(f"Launching parallel heavy table syncs using {self.max_workers} threads...")
        
        # 2. Parallelize incremental syncing using the perfect audit_timestamp column
        heavy_tasks =[
            ("contact_master_v3_dimension_current", CM_PATH, "contact_master_key", "audit_timestamp"),
            ("contact_method_v3_dimension_current", METHOD_PATH, "contact_method_key", "audit_timestamp"),
            ("contact_privacy_preference_v3_dimension_current", PRIVACY_PATH, "privacy_preference_key", "audit_timestamp"),
            ("location_company_v2_dimension", LOC_PATH, "sk_location_company_business_view", "audit_timestamp")
        ]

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