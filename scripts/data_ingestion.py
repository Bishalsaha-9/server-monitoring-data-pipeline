
import pandas as pd
import hashlib
import logging
import os
import pyodbc
from datetime import datetime

# ── Logging setup ──────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  [%(levelname)s]  %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("ingestion_log.txt", mode="w"),
    ],
)
logger = logging.getLogger(__name__)


# ── SQL Server Configuration ───────────────────────────────────────────────────

SQL_SERVER_NAME = os.getenv("SQL_SERVER_NAME", "BISHALPC")
SQL_DATABASE    = os.getenv("SQL_DATABASE",    "Neo_DB")

# Windows Authentication connection string – no username/password needed
CONNECTION_STRING = (
    f"Driver={{ODBC Driver 17 for SQL Server}};"
    f"Server={SQL_SERVER_NAME};"
    f"Database={SQL_DATABASE};"
    f"Trusted_Connection=yes;"
    f"TrustServerCertificate=yes;"
    f"Encrypt=yes;"
)

# For Azure SQL (future migration) – only the connection string needs updating:
# CONNECTION_STRING = (
#     "Driver={ODBC Driver 18 for SQL Server};"
#     "Server=yourserver.database.windows.net;"
#     "Database=ABCServerLogs;"
#     "Uid=yourusername;Pwd=yourpassword;"
#     "Encrypt=yes;TrustServerCertificate=no;"
# )


# ── Constants ──────────────────────────────────────────────────────────────────
INPUT_FILE  = "Sample_Data_Ingestion.csv"
OUTPUT_FILE = "ingested_data.csv"

REQUIRED_COLUMNS = [
    "Server_ID", "Hostname", "IP_Address", "OS_Type", "Server_Location",
    "CPU_Utilization (%)", "Memory_Usage (%)", "Disk_IO (%)",
    "Network_Traffic_In (MB/s)", "Network_Traffic_Out (MB/s)",
    "Uptime (Hours)", "Downtime (Hours)",
    "Admin_Name", "Admin_Email", "Admin_Phone", "Log_Timestamp",
]

NUMERIC_RANGES = {
    "CPU_Utilization (%)":        (0, 100),
    "Memory_Usage (%)":           (0, 100),
    "Disk_IO (%)":                (0, 100),
    "Network_Traffic_In (MB/s)":  (0, 10_000),
    "Network_Traffic_Out (MB/s)": (0, 10_000),
    "Uptime (Hours)":             (0, 24),
    "Downtime (Hours)":           (0, 24),
}

PII_COLUMNS      = ["IP_Address", "Admin_Name", "Admin_Email", "Admin_Phone"]
TIMESTAMP_COLUMN = "Log_Timestamp"
TIMESTAMP_FORMAT = "%d-%m-%Y %H:%M"


# ── SQL Schema ─────────────────────────────────────────────────────────────────
CREATE_RAW_TABLE_SQL = """
IF NOT EXISTS (
    SELECT * FROM sysobjects
    WHERE name='raw_server_logs' AND xtype='U'
)
CREATE TABLE raw_server_logs (
    id                   INT IDENTITY(1,1) PRIMARY KEY,
    Server_ID            NVARCHAR(100),
    Hostname             NVARCHAR(100),
    IP_Address_Hash      NVARCHAR(256),
    OS_Type              NVARCHAR(100),
    Server_Location      NVARCHAR(100),
    CPU_Utilization      FLOAT,
    Memory_Usage         FLOAT,
    Disk_IO              FLOAT,
    Network_Traffic_In   FLOAT,
    Network_Traffic_Out  FLOAT,
    Uptime_Hours         FLOAT,
    Downtime_Hours       FLOAT,
    Admin_Name_Hash      NVARCHAR(256),
    Admin_Email_Hash     NVARCHAR(256),
    Admin_Phone_Hash     NVARCHAR(256),
    Log_Timestamp        DATETIME,
    Ingested_At          DATETIME DEFAULT GETDATE()
);
"""

INSERT_RAW_SQL = """
INSERT INTO raw_server_logs (
    Server_ID, Hostname, IP_Address_Hash, OS_Type, Server_Location,
    CPU_Utilization, Memory_Usage, Disk_IO,
    Network_Traffic_In, Network_Traffic_Out,
    Uptime_Hours, Downtime_Hours,
    Admin_Name_Hash, Admin_Email_Hash, Admin_Phone_Hash,
    Log_Timestamp
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


# ── Helper functions ───────────────────────────────────────────────────────────

def hash_value(value: str) -> str:
    """One-way SHA-256 hash – anonymizes PII while keeping a consistent identifier."""
    return hashlib.sha256(str(value).encode()).hexdigest()


def load_csv(filepath: str) -> pd.DataFrame:
    """Load the raw CSV file and perform an initial schema check."""
    logger.info(f"Loading file: {filepath}")

    if not os.path.exists(filepath):
        logger.error(f"File not found: {filepath}")
        raise FileNotFoundError(f"Input file not found: {filepath}")

    df = pd.read_csv(filepath)
    logger.info(f"Loaded {len(df)} rows and {len(df.columns)} columns.")

    missing_cols = set(REQUIRED_COLUMNS) - set(df.columns)
    if missing_cols:
        logger.error(f"Missing columns in source file: {missing_cols}")
        raise ValueError(f"Schema mismatch – missing columns: {missing_cols}")

    logger.info("Schema validation passed – all required columns present.")
    return df


def check_nulls(df: pd.DataFrame) -> pd.DataFrame:
    """Drop rows with null values and log how many were affected."""
    null_counts = df.isnull().sum()
    total_nulls = null_counts.sum()

    if total_nulls == 0:
        logger.info("Null check passed – no missing values found.")
    else:
        logger.warning(f"Found {total_nulls} null value(s):")
        for col, count in null_counts[null_counts > 0].items():
            logger.warning(f"  → {col}: {count} nulls")
        before = len(df)
        df     = df.dropna()
        logger.warning(f"Dropped {before - len(df)} rows. Remaining: {len(df)}")

    return df


def validate_numeric_ranges(df: pd.DataFrame) -> pd.DataFrame:
    """Remove rows where numeric columns fall outside valid bounds."""
    anomaly_mask = pd.Series(False, index=df.index)

    for col, (low, high) in NUMERIC_RANGES.items():
        if col not in df.columns:
            continue
        out_of_range = (df[col] < low) | (df[col] > high)
        count        = out_of_range.sum()
        if count > 0:
            logger.warning(f"Range violation in '{col}': {count} row(s) outside [{low}, {high}].")
            anomaly_mask |= out_of_range

    if anomaly_mask.any():
        before = len(df)
        df     = df[~anomaly_mask]
        logger.warning(f"Removed {before - len(df)} out-of-range rows. Remaining: {len(df)}")
    else:
        logger.info("Range validation passed – all values within expected bounds.")

    return df


def validate_uptime_consistency(df: pd.DataFrame) -> pd.DataFrame:
    """Ensure Uptime + Downtime = 24 hours (±0.5h tolerance)."""
    total_hours  = df["Uptime (Hours)"] + df["Downtime (Hours)"]
    inconsistent = (total_hours < 23.5) | (total_hours > 24.5)
    count        = inconsistent.sum()

    if count > 0:
        logger.warning(f"Uptime/Downtime inconsistency in {count} row(s).")
        df = df[~inconsistent]
        logger.warning(f"Removed {count} rows. Remaining: {len(df)}")
    else:
        logger.info("Uptime consistency check passed.")

    return df


def parse_timestamps(df: pd.DataFrame) -> pd.DataFrame:
    """Convert Log_Timestamp string to datetime objects."""
    before               = len(df)
    df[TIMESTAMP_COLUMN] = pd.to_datetime(
        df[TIMESTAMP_COLUMN], format=TIMESTAMP_FORMAT, errors="coerce"
    )
    failed = df[TIMESTAMP_COLUMN].isnull().sum()

    if failed > 0:
        logger.warning(f"Could not parse {failed} timestamp(s) – dropping those rows.")
        df = df.dropna(subset=[TIMESTAMP_COLUMN])

    logger.info(f"Timestamps parsed. {len(df)} valid rows (dropped {before - len(df)}).")
    return df


def mask_pii(df: pd.DataFrame) -> pd.DataFrame:
    """Replace PII columns with SHA-256 hashes."""
    for col in PII_COLUMNS:
        if col in df.columns:
            df[col] = df[col].apply(hash_value)
            logger.info(f"PII masked: '{col}' → SHA-256 hash.")
    return df


def save_local(df: pd.DataFrame, filepath: str) -> None:
    """Save the cleaned DataFrame locally as a CSV backup."""
    df.to_csv(filepath, index=False)
    logger.info(f"Local backup saved: {filepath}  ({len(df)} rows)")


# ── SQL Server functions ───────────────────────────────────────────────────────

def get_sql_connection():
    
    try:
        conn = pyodbc.connect(CONNECTION_STRING, timeout=5)
        logger.info(f"Connected to SQL Server: {SQL_SERVER_NAME} → {SQL_DATABASE}")
        return conn
    except pyodbc.Error as e:
        logger.warning(f"Could not connect to SQL Server: {e}")
        logger.warning("─" * 50)
        logger.warning("Troubleshooting tips:")
        logger.warning(f"  1. Check SQL_SERVER_NAME = '{SQL_SERVER_NAME}' matches your SSMS login screen")
        logger.warning(f"  2. Ensure database '{SQL_DATABASE}' exists (run: CREATE DATABASE {SQL_DATABASE})")
        logger.warning("  3. Confirm SQL Server service is running in Windows Services")
        logger.warning("─" * 50)
        logger.warning("Pipeline continuing with local file storage only.")
        return None


def create_raw_table(conn) -> None:
    """
    Create the raw_server_logs table if it doesn't already exist.
    
    """
    try:
        cursor = conn.cursor()
        cursor.execute(CREATE_RAW_TABLE_SQL)
        conn.commit()
        logger.info("Table ready: raw_server_logs")
    except pyodbc.Error as e:
        logger.error(f"Failed to create table: {e}")
        raise


def insert_raw_data(conn, df: pd.DataFrame) -> None:
    
    cursor = conn.cursor()

    rows = [
        (
            row["Server_ID"],
            row["Hostname"],
            row["IP_Address"],
            row["OS_Type"],
            row["Server_Location"],
            row["CPU_Utilization (%)"],
            row["Memory_Usage (%)"],
            row["Disk_IO (%)"],
            row["Network_Traffic_In (MB/s)"],
            row["Network_Traffic_Out (MB/s)"],
            row["Uptime (Hours)"],
            row["Downtime (Hours)"],
            row["Admin_Name"],
            row["Admin_Email"],
            row["Admin_Phone"],
            row["Log_Timestamp"],
        )
        for _, row in df.iterrows()
    ]

    try:
        cursor.executemany(INSERT_RAW_SQL, rows)
        conn.commit()
        logger.info(f"Inserted {len(rows)} rows into raw_server_logs ✓")
    except pyodbc.Error as e:
        conn.rollback()
        logger.error(f"Insert failed – transaction rolled back: {e}")
        raise


def load_to_sql_server(df: pd.DataFrame) -> None:
    """
    Falls back gracefully if SQL Server is unavailable.
    """
    logger.info("─" * 50)
    logger.info("Attempting SQL Server upload...")

    conn = get_sql_connection()

    if conn is None:
        logger.warning("Skipping SQL Server insert. Local CSV backup is available.")
        return

    try:
        create_raw_table(conn)
        insert_raw_data(conn, df)
        logger.info("SQL Server ingestion complete ✓")
    except Exception as e:
        logger.error(f"SQL Server operation failed: {e}")
        logger.warning("Local CSV backup remains available as fallback.")
    finally:
        conn.close()
        logger.info("SQL Server connection closed.")


# ── Main pipeline ──────────────────────────────────────────────────────────────

def run_ingestion(input_file: str = INPUT_FILE, output_file: str = OUTPUT_FILE) -> pd.DataFrame:
    logger.info("=" * 60)
    logger.info("  XYZ Corporation – Data Ingestion Pipeline  ")
    logger.info(f"  Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 60)

    # Step 1 – Load raw CSV and validate schema
    df = load_csv("Sample_Data_Ingestion.csv")

    # Step 2 – Drop rows with null values
    df = check_nulls(df)

    # Step 3 – Remove rows with out-of-range numeric values
    df = validate_numeric_ranges(df)

    # Step 4 – Validate uptime + downtime = 24 hours
    df = validate_uptime_consistency(df)

    # Step 5 – Parse timestamp strings to datetime
    df = parse_timestamps(df)

    # Step 6 – Hash all PII fields (IP, name, email, phone)
    df = mask_pii(df)

    # Step 7 – Always save a local CSV backup first
    save_local(df, output_file)

    # Step 8 – Attempt SQL Server insert (falls back gracefully if unavailable)
    load_to_sql_server(df)

    logger.info("=" * 60)
    logger.info("  Ingestion complete.")
    logger.info("=" * 60)

    return df


if __name__ == "__main__":
    run_ingestion(input_file=INPUT_FILE, output_file=OUTPUT_FILE)
