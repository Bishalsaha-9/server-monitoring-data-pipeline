
 
USE Neo_DB;
GO
 
 
IF EXISTS (
    SELECT * FROM sysobjects
    WHERE name = 'transformed_server_logs' AND xtype = 'U'
)
BEGIN
    DROP TABLE transformed_server_logs;
    PRINT 'Existing transformed_server_logs table dropped.';
END
GO
 
 
-- ============================================================
--  SECTION 2: CREATE TABLE

 
CREATE TABLE transformed_server_logs (
 
    -- ── Primary Key ───────────────────────────────────────────
    id                       INT IDENTITY(1,1) PRIMARY KEY,
 
    -- ── Original columns (carried from raw_server_logs) ──────
    Server_ID                NVARCHAR(100),
    Hostname                 NVARCHAR(100),
    IP_Address_Hash          NVARCHAR(256),   -- SHA-256 hashed PII
    OS_Type                  NVARCHAR(100),
    Server_Location          NVARCHAR(100),
    CPU_Utilization          FLOAT,           -- % (0-100)
    Memory_Usage             FLOAT,           -- % (0-100)
    Disk_IO                  FLOAT,           -- % (0-100)
    Network_Traffic_In       FLOAT,           -- MB/s
    Network_Traffic_Out      FLOAT,           -- MB/s
    Uptime_Hours             FLOAT,           -- hours per day
    Downtime_Hours           FLOAT,           -- hours per day
    Log_Timestamp            DATETIME,        -- original log time
 
    
    Availability_Pct         FLOAT,
 
    
    Total_Network_Traffic    FLOAT,           -- MB/s (in + out)
 
    Resource_Pressure_Score  FLOAT,
 
    CPU_Health               NVARCHAR(20),
 
    
    Memory_Health            NVARCHAR(20),
 
   
    Health_Status            NVARCHAR(20),
 
   
    Is_Anomaly               BIT,
 
    Instance_Size            NVARCHAR(20),
    
    Transformed_At           DATETIME DEFAULT GETDATE()
 
);
GO
 
PRINT 'transformed_server_logs table created successfully.';
GO
 
 
-- ============================================================
--  SECTION 3: INSERT TRANSFORMED DATA

 
INSERT INTO transformed_server_logs (
    Server_ID,
    Hostname,
    IP_Address_Hash,
    OS_Type,
    Server_Location,
    CPU_Utilization,
    Memory_Usage,
    Disk_IO,
    Network_Traffic_In,
    Network_Traffic_Out,
    Uptime_Hours,
    Downtime_Hours,
    Log_Timestamp,
    Availability_Pct,
    Total_Network_Traffic,
    Resource_Pressure_Score,
    CPU_Health,
    Memory_Health,
    Health_Status,
    Is_Anomaly,
    Instance_Size
)
SELECT
 
    -- ── Original columns ──────────────────────────────────────
    Server_ID,
    Hostname,
    IP_Address_Hash,
    OS_Type,
    Server_Location,
    CPU_Utilization,
    Memory_Usage,
    Disk_IO,
    Network_Traffic_In,
    Network_Traffic_Out,
    Uptime_Hours,
    Downtime_Hours,
    Log_Timestamp,
 
    -- ── Availability % ───────────────────────────────────────
    ROUND((Uptime_Hours / 24.0) * 100, 2),
 
    -- ── Total Network Traffic ─────────────────────────────────
    ROUND(Network_Traffic_In + Network_Traffic_Out, 2),
 
    -- ── Resource Pressure Score ───────────────────────────────
    ROUND(
        (CPU_Utilization * 0.40) +
        (Memory_Usage    * 0.35) +
        (Disk_IO         * 0.25),
    2),
 
    -- ── CPU Health Classification ─────────────────────────────
  
    CASE
        WHEN CPU_Utilization >= 90 THEN 'Critical'
        WHEN CPU_Utilization >= 75 THEN 'Warning'
        ELSE 'Healthy'
    END,
 
    -- ── Memory Health Classification ──────────────────────────
    CASE
        WHEN Memory_Usage >= 90 THEN 'Critical'
        WHEN Memory_Usage >= 75 THEN 'Warning'
        ELSE 'Healthy'
    END,
 
    -- ── Overall Health Status ─────────────────────────────────
   
    CASE
        WHEN CPU_Utilization >= 90 OR Memory_Usage >= 90
            THEN 'Critical'
        WHEN CPU_Utilization >= 75 OR Memory_Usage >= 75
            THEN 'Warning'
        WHEN Uptime_Hours < 19
            THEN 'Degraded'
        ELSE 'Healthy'
    END,
 
    -- ── Anomaly Flag ──────────────────────────────────────────
    
    CASE
        WHEN CPU_Utilization > 75
         AND Memory_Usage    > 75
         AND Disk_IO         > 70
        THEN 1
        ELSE 0
    END,
 
   
    -- ── Instance Size ─────────────────────────────────────────
    
    CASE
        WHEN ROUND(
                (CPU_Utilization * 0.40) +
                (Memory_Usage    * 0.35) +
                (Disk_IO         * 0.25), 2
             ) >= 75 THEN 'Large'
        WHEN ROUND(
                (CPU_Utilization * 0.40) +
                (Memory_Usage    * 0.35) +
                (Disk_IO         * 0.25), 2
             ) >= 45 THEN 'Medium'
        ELSE 'Small'
    END
 
FROM raw_server_logs;