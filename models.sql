-- Lab QA IQR Monitoring - Database Schema
-- PostgreSQL DDL for all tables

-- Create sequence for unique IDs
CREATE SEQUENCE IF NOT EXISTS record_id_seq;

-- Staging table for raw lab results
CREATE TABLE IF NOT EXISTS stg_results (
    id BIGINT PRIMARY KEY DEFAULT nextval('record_id_seq'),
    lab_system_acn TEXT,
    lab_name_raw TEXT,
    lab_id TEXT, -- Canonical lab identifier (populated during harmonization)
    order_code TEXT,
    result_name TEXT,
    canonical_test TEXT, -- Canonical test name (populated during harmonization)
    loinc_code TEXT,
    result_value TEXT,
    result_flag TEXT, -- POS/NEG/EQUIV/UNINT
    result_date DATE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Reference table for lab name mappings
CREATE TABLE IF NOT EXISTS ref_lab_map (
    id BIGINT PRIMARY KEY DEFAULT nextval('record_id_seq'),
    pattern TEXT NOT NULL UNIQUE, -- Regex pattern
    canonical_lab TEXT NOT NULL,
    notes TEXT,
    active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Reference table for test name mappings
CREATE TABLE IF NOT EXISTS ref_test_map (
    id BIGINT PRIMARY KEY DEFAULT nextval('record_id_seq'),
    pattern TEXT NOT NULL UNIQUE, -- Regex pattern
    canonical_test TEXT NOT NULL,
    loinc_code TEXT,
    notes TEXT,
    active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Weekly aggregated lab metrics
CREATE TABLE IF NOT EXISTS fact_weekly_lab_metrics (
    id BIGINT PRIMARY KEY DEFAULT nextval('record_id_seq'),
    lab_id TEXT NOT NULL,
    canonical_test TEXT NOT NULL,
    week_start DATE NOT NULL, -- Monday of the week
    total_count INTEGER NOT NULL DEFAULT 0,
    positive_count INTEGER NOT NULL DEFAULT 0,
    negative_count INTEGER NOT NULL DEFAULT 0,
    equivocal_count INTEGER NOT NULL DEFAULT 0,
    uninterpreted_count INTEGER NOT NULL DEFAULT 0,
    positivity_rate DOUBLE PRECISION, -- positive_count / total_count, clipped [0,1]
    equivocal_rate DOUBLE PRECISION, -- equivocal_count / total_count, clipped [0,1]
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(lab_id, canonical_test, week_start)
);

-- Expected ranges computed using IQR methodology
CREATE TABLE IF NOT EXISTS fact_weekly_expected_ranges (
    id BIGINT PRIMARY KEY DEFAULT nextval('record_id_seq'),
    lab_id TEXT NOT NULL,
    canonical_test TEXT NOT NULL,
    week_start DATE NOT NULL, -- Week for which range is computed
    metric TEXT NOT NULL DEFAULT 'positivity_rate', -- Metric being analyzed
    q1 DOUBLE PRECISION, -- 25th percentile
    q3 DOUBLE PRECISION, -- 75th percentile
    iqr DOUBLE PRECISION, -- q3 - q1
    exp_range_l DOUBLE PRECISION, -- Lower bound: max(q1 - 1.5*iqr*m_iqr, 0)
    exp_range_h DOUBLE PRECISION, -- Upper bound: min(q3 + 1.5*iqr*m_iqr, 1)
    window_weeks INTEGER DEFAULT 104, -- Number of weeks used in calculation
    m_iqr DOUBLE PRECISION DEFAULT 2.0, -- IQR multiplier
    computed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(lab_id, canonical_test, week_start, metric)
);

-- Quality flags for values outside expected ranges
CREATE TABLE IF NOT EXISTS fact_weekly_flags (
    id BIGINT PRIMARY KEY DEFAULT nextval('record_id_seq'),
    lab_id TEXT NOT NULL,
    canonical_test TEXT NOT NULL,
    week_start DATE NOT NULL,
    metric TEXT NOT NULL DEFAULT 'positivity_rate',
    value DOUBLE PRECISION, -- Observed value
    exp_range_l DOUBLE PRECISION, -- Expected lower bound
    exp_range_h DOUBLE PRECISION, -- Expected upper bound
    deviation_pct_points DOUBLE PRECISION, -- Signed deviation in percentage points
    severity TEXT CHECK (severity IN ('info', 'warn', 'critical')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(lab_id, canonical_test, week_start, metric)
);

-- ETL execution log
CREATE TABLE IF NOT EXISTS etl_log (
    id BIGINT PRIMARY KEY DEFAULT nextval('record_id_seq'),
    job_id TEXT UNIQUE NOT NULL,
    started_at TIMESTAMP,
    ended_at TIMESTAMP,
    status TEXT CHECK (status IN ('running', 'completed', 'failed')) DEFAULT 'running',
    rows_processed INTEGER,
    error_message TEXT,
    sql_text TEXT, -- SQL used in aggregation step
    config_snapshot TEXT, -- JSON snapshot of configuration
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create indexes for performance
CREATE INDEX IF NOT EXISTS idx_stg_results_lab_test_date 
    ON stg_results(lab_id, canonical_test, result_date);

CREATE INDEX IF NOT EXISTS idx_stg_results_date 
    ON stg_results(result_date);

CREATE INDEX IF NOT EXISTS idx_weekly_metrics_lab_test_week 
    ON fact_weekly_lab_metrics(lab_id, canonical_test, week_start);

CREATE INDEX IF NOT EXISTS idx_weekly_metrics_week 
    ON fact_weekly_lab_metrics(week_start);

CREATE INDEX IF NOT EXISTS idx_expected_ranges_lab_test_week 
    ON fact_weekly_expected_ranges(lab_id, canonical_test, week_start);

CREATE INDEX IF NOT EXISTS idx_flags_severity_created 
    ON fact_weekly_flags(severity, created_at);

CREATE INDEX IF NOT EXISTS idx_flags_lab_test_week 
    ON fact_weekly_flags(lab_id, canonical_test, week_start);

CREATE INDEX IF NOT EXISTS idx_etl_log_started 
    ON etl_log(started_at);

-- Create views for common queries
CREATE OR REPLACE VIEW v_current_week_summary AS
SELECT 
    m.lab_id,
    m.canonical_test,
    m.total_count,
    m.positivity_rate,
    CASE 
        WHEN f.severity IS NOT NULL THEN f.severity 
        ELSE 'normal' 
    END as status,
    f.deviation_pct_points
FROM fact_weekly_lab_metrics m
LEFT JOIN fact_weekly_flags f ON (
    m.lab_id = f.lab_id AND 
    m.canonical_test = f.canonical_test AND 
    m.week_start = f.week_start
)
WHERE m.week_start = date_trunc('week', CURRENT_DATE)::DATE;

CREATE OR REPLACE VIEW v_lab_test_latest AS
SELECT DISTINCT
    lab_id,
    canonical_test,
    MAX(week_start) OVER (PARTITION BY lab_id, canonical_test) as latest_week
FROM fact_weekly_lab_metrics;

CREATE OR REPLACE VIEW v_critical_flags_recent AS
SELECT 
    f.*,
    m.total_count
FROM fact_weekly_flags f
JOIN fact_weekly_lab_metrics m ON (
    f.lab_id = m.lab_id AND 
    f.canonical_test = m.canonical_test AND 
    f.week_start = m.week_start
)
WHERE f.severity = 'critical'
  AND f.created_at >= CURRENT_DATE - INTERVAL '7 days'
ORDER BY f.created_at DESC, ABS(f.deviation_pct_points) DESC;

-- Note: DuckDB doesn't support user-defined functions in SQL
-- Functions get_week_start() and clip_rate() are handled in application code

-- Materialized view for dashboard KPIs (refresh manually or via trigger)
CREATE OR REPLACE VIEW v_dashboard_kpis AS
WITH current_week AS (
    SELECT date_trunc('week', CURRENT_DATE)::DATE as week_start
),
lab_counts AS (
    SELECT COUNT(DISTINCT lab_id) as total_labs
    FROM fact_weekly_lab_metrics
    WHERE week_start >= (SELECT week_start FROM current_week) - INTERVAL '4 weeks'
),
test_counts AS (
    SELECT COUNT(DISTINCT canonical_test) as total_tests
    FROM fact_weekly_lab_metrics
    WHERE week_start >= (SELECT week_start FROM current_week) - INTERVAL '4 weeks'
),
flag_counts AS (
    SELECT COUNT(*) as flags_this_week
    FROM fact_weekly_flags
    WHERE week_start = (SELECT week_start FROM current_week)
),
total_combinations AS (
    SELECT COUNT(*) as total_lab_test_weeks
    FROM fact_weekly_lab_metrics
    WHERE week_start = (SELECT week_start FROM current_week)
)
SELECT 
    l.total_labs,
    t.total_tests,
    f.flags_this_week,
    CASE 
        WHEN tc.total_lab_test_weeks > 0 
        THEN (f.flags_this_week::DOUBLE PRECISION / tc.total_lab_test_weeks * 100) 
        ELSE 0 
    END as pct_out_of_range
FROM lab_counts l
CROSS JOIN test_counts t
CROSS JOIN flag_counts f
CROSS JOIN total_combinations tc;

-- Insert default mapping rules
INSERT INTO ref_lab_map (pattern, canonical_lab, notes) VALUES
('(?i).*lab.*1.*', 'Lab1', 'Default Lab 1 pattern'),
('(?i).*lab.*2.*', 'Lab2', 'Default Lab 2 pattern'),
('(?i).*lab.*3.*', 'Lab3', 'Default Lab 3 pattern'),
('(?i).*lab.*4.*', 'Lab4', 'Default Lab 4 pattern'),
('(?i).*lab.*5.*', 'Lab5', 'Default Lab 5 pattern'),
('(?i).*oac.*', 'Eric', 'Eric OAC pattern'),
('(?i).*pathology.*', 'Pathology', 'Pathology lab pattern'),
('(?i).*clinical.*', 'Clinical', 'Clinical lab pattern')
ON CONFLICT (pattern) DO UPDATE SET
canonical_lab = EXCLUDED.canonical_lab,
notes = EXCLUDED.notes;

INSERT INTO ref_test_map (pattern, canonical_test, loinc_code, notes) VALUES
('(?i)buprenorphine', 'BUPRENORPHINE', '3397-7', 'Buprenorphine test'),
('(?i)rpr', 'RPR', '20507-0', 'Rapid Plasma Reagin test'),
('(?i)phago', 'PHAGO', '13954-3', 'Phagocytosis test'),
('(?i).*cocaine.*', 'COCAINE', '3397-8', 'Cocaine test'),
('(?i).*morphine.*', 'MORPHINE', '3527-9', 'Morphine test'),
('(?i).*amphetamine.*', 'AMPHETAMINE', '3298-7', 'Amphetamine test'),
('(?i).*cannabis.*', 'CANNABIS', '3427-2', 'Cannabis test'),
('(?i).*heroin.*', 'HEROIN', '3879-4', 'Heroin test')
ON CONFLICT (pattern) DO UPDATE SET
canonical_test = EXCLUDED.canonical_test,
loinc_code = EXCLUDED.loinc_code,
notes = EXCLUDED.notes;

-- Note: DuckDB doesn't support triggers or PL/pgSQL
-- updated_at fields are managed in application code

-- Note: DuckDB doesn't support triggers, so updated_at fields need to be managed in application code

-- PostgreSQL optimization settings (applied via database configuration)
-- Note: PRAGMA statements are DuckDB-specific and not needed for PostgreSQL

-- The schema is complete and ready for the Lab QA IQR Monitoring system
