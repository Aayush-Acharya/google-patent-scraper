import os
import time
import logging
from pathlib import Path

from google.cloud import bigquery
import mysql.connector
from mysql.connector import errorcode

os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = r"C:\Users\locatiion\gcp-key.json"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger(__name__)

MYSQL_CONFIG = {
    "host": os.getenv("MYSQL_HOST", "localhost"),
    "port": int(os.getenv("MYSQL_PORT", 3306)),
    "user": os.getenv("MYSQL_USER", "root"),
    "password": os.getenv("MYSQL_PASSWORD", "MYSQL PASS"),
    "database": os.getenv("MYSQL_DB", "patent_db"),
    "allow_local_infile": True,
    "use_pure": True,
}

TABLE_NAME = "Patent"
COLUMN_NAME = "Patent_Id"
CSV_PATH = Path(__file__).parent / "patent_ids_staging.csv"

QUERY_LIMIT = "" 

QUERY = f"""
    SELECT publication_number
    FROM `patents-public-data.patents.publications`
    WHERE publication_number IS NOT NULL
    {QUERY_LIMIT}
"""

PAGE_SIZE = 100_000
PROGRESS_EVERY = 1_000_000


# DATABASE SETUP
def ensure_table_ready(cnx: mysql.connector.MySQLConnection) -> None:
    """Ensures the target table has the correct column type and a primary key."""
    with cnx.cursor() as cursor:
        try:
            logger.info(f"Ensuring column {COLUMN_NAME} is VARCHAR(20)...")
            cursor.execute(f"ALTER TABLE {TABLE_NAME} MODIFY {COLUMN_NAME} VARCHAR(20) NOT NULL")
        except mysql.connector.Error as err:
            logger.debug(f"Modify Column Note: {err.msg}")

        try:
            logger.info(f"Ensuring {COLUMN_NAME} is the Primary Key...")
            cursor.execute(f"ALTER TABLE {TABLE_NAME} ADD PRIMARY KEY ({COLUMN_NAME})")
        except mysql.connector.Error as err:
            if err.errno != errorcode.ER_MULTIPLE_PRI_KEY:
                logger.warning(f"Could not add primary key: {err.msg}")
        
        cnx.commit()


# EXTRACTION PHASE (BigQuery -> Local CSV)
def fetch_ids_to_csv() -> int:
    """Streams data from BigQuery into a local CSV file safely."""
    client = bigquery.Client()
    logger.info(f"Connected to BigQuery project: {client.project}")

    query_job = client.query(QUERY)
    rows = query_job.result(page_size=PAGE_SIZE)
    total = rows.total_rows or 0
    logger.info(f"Found {total:,} patent publications. Starting stream to disk...")

    start = time.time()
    written = 0

    # Using direct file write (bypassing csv module) for maximum speed on single-column data
    with open(CSV_PATH, "w", newline="\n", encoding="utf-8") as f:
        for page in rows.pages:
            for row in page:
                if row.publication_number:
                    # Write directly with newline to match MySQL expected line endings
                    f.write(f"{row.publication_number}\n")
                    written += 1
                    
                    if written % PROGRESS_EVERY == 0:
                        rate = written / (time.time() - start)
                        logger.info(f"Extracted: {written:,} rows -- Speed: {rate:,.0f} rows/sec")

    elapsed = time.time() - start
    logger.info(f"Extraction complete. Saved {written:,} IDs to disk in {elapsed:,.0f} seconds.")
    return written


# LOAD PHASE (Local CSV -> MySQL)
def load_csv_into_mysql() -> None:
    """Bulk loads the staging CSV into MySQL using LOAD DATA INFILE."""
    if not CSV_PATH.exists():
        logger.error(f"Cannot load data: {CSV_PATH} does not exist.")
        return

    logger.info("Connecting to MySQL...")
    cnx = None
    try:
        cnx = mysql.connector.connect(**MYSQL_CONFIG)
        ensure_table_ready(cnx)

        # Windows path standardization for MySQL
        mysql_safe_path = str(CSV_PATH).replace("\\", "/")

        sql = f"""
            LOAD DATA LOCAL INFILE '{mysql_safe_path}'
            IGNORE INTO TABLE {TABLE_NAME}
            FIELDS TERMINATED BY ','
            LINES TERMINATED BY '\\n'
            ({COLUMN_NAME})
        """

        with cnx.cursor() as cursor:
            logger.info("Executing LOAD DATA LOCAL INFILE... (This may take several minutes)")
            start = time.time()
            cursor.execute(sql)
            cnx.commit()
            
            elapsed = time.time() - start
            logger.info(f"Success! Inserted {cursor.rowcount:,} new rows in {elapsed:,.0f} seconds.")

    except mysql.connector.Error as err:
        logger.error(f"MySQL Database Error: {err}")
        if err.errno == 1148:
            logger.error("HINT: The MySQL server is blocking local file uploads. "
                         "You must set 'local_infile=ON' in your MySQL server configuration (my.cnf/my.ini).")
    finally:
        if cnx and cnx.is_connected():
            cnx.close()
            logger.info("MySQL connection closed safely.")


# MAIN PIPELINE
def main():
    logger.info("=== Starting Patent ETL Pipeline ===")
    
    try:
        written = fetch_ids_to_csv()
        if written == 0:
            logger.warning("No rows extracted from BigQuery. Exiting pipeline.")
            return
            
        load_csv_into_mysql()
        
        # Disk cleanup
        if CSV_PATH.exists():
            CSV_PATH.unlink()
            logger.info("Cleaned up staging CSV file from local disk.")
            
        logger.info("=== Pipeline Completed Successfully ===")

    except Exception as e:
        logger.critical(f"Pipeline failed with an unexpected error: {e}", exc_info=True)


if __name__ == "__main__":
    main()