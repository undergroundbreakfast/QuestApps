import logging
from datetime import datetime, timedelta
from typing import Dict, Any
import uuid
import re

from database import DatabaseManager
from bands import BandsCalculator
from alerts import AlertManager

logger = logging.getLogger(__name__)

class ETLProcessor:
    def __init__(self, db_manager: DatabaseManager, config: Dict[str, Any]):
        self.db_manager = db_manager
        self.config = config
        self.bands_calculator = BandsCalculator(db_manager, config)
        self.alert_manager = AlertManager(config)
    
    async def run_full_pipeline(self) -> Dict[str, Any]:
        """Run the complete ETL pipeline"""
        job_id = str(uuid.uuid4())
        started_at = datetime.utcnow()
        
        try:
            logger.info(f"Starting ETL pipeline {job_id}")
            
            # Log start
            self.db_manager.execute_sql("""
                INSERT INTO etl_log (job_id, started_at, status)
                VALUES (?, ?, 'running')
            """, [job_id, started_at])
            
            # Step 1: Harmonize and normalize
            harmonize_result = await self.harmonize_data()
            
            # Step 2: Weekly aggregation
            aggregate_result = await self.aggregate_weekly_metrics()
            
            # Step 3: Compute expected ranges
            bands_result = await self.bands_calculator.compute_expected_ranges()
            
            # Step 4: Flag outliers
            flag_result = await self.flag_outliers()
            
            # Step 5: Send alerts
            alert_result = await self.alert_manager.send_alerts()
            
            # Log completion
            ended_at = datetime.utcnow()
            
            self.db_manager.execute_sql("""
                UPDATE etl_log 
                SET ended_at = ?, status = 'completed',
                    rows_processed = ?,
                    sql_text = ?
                WHERE job_id = ?
            """, [
                ended_at, 
                harmonize_result.get('rows_processed', 0),
                "Full ETL Pipeline",
                job_id
            ])
            
            result = {
                "job_id": job_id,
                "status": "success",
                "duration_seconds": (ended_at - started_at).total_seconds(),
                "harmonize": harmonize_result,
                "aggregate": aggregate_result,
                "bands": bands_result,
                "flags": flag_result,
                "alerts": alert_result
            }
            
            logger.info(f"ETL pipeline {job_id} completed successfully")
            return result
            
        except Exception as e:
            logger.error(f"ETL pipeline {job_id} failed: {e}")
            
            # Log failure
            self.db_manager.execute_sql("""
                UPDATE etl_log 
                SET ended_at = ?, status = 'failed', error_message = ?
                WHERE job_id = ?
            """, [datetime.utcnow(), str(e), job_id])
            
            raise
    
    async def harmonize_data(self) -> Dict[str, Any]:
        """Harmonize lab names and test names using regex mapping"""
        try:
            logger.info("Starting data harmonization")
            
            # First, ensure mapping tables have default data
            await self.seed_mapping_tables()
            
            # Get mapping rules
            lab_maps = self.db_manager.execute_sql(
                "SELECT pattern, canonical_lab FROM ref_lab_map"
            ).fetchall()
            
            test_maps = self.db_manager.execute_sql(
                "SELECT pattern, canonical_test FROM ref_test_map"
            ).fetchall()
            
            # Apply lab mappings
            for pattern, canonical_lab in lab_maps:
                self.db_manager.execute_sql("""
                    UPDATE stg_results 
                    SET lab_id = ?
                    WHERE lab_id IS NULL AND lab_name_raw ~ ?
                """, [canonical_lab, pattern])
            
            # Set default lab_id for unmatched
            self.db_manager.execute_sql("""
                UPDATE stg_results 
                SET lab_id = lab_name_raw
                WHERE lab_id IS NULL
            """)
            
            # Apply test mappings
            for pattern, canonical_test in test_maps:
                self.db_manager.execute_sql("""
                    UPDATE stg_results 
                    SET canonical_test = ?
                    WHERE canonical_test IS NULL AND result_name ~ ?
                """, [canonical_test, pattern])
            
            # Set default canonical_test for unmatched
            self.db_manager.execute_sql("""
                UPDATE stg_results 
                SET canonical_test = result_name
                WHERE canonical_test IS NULL
            """)
            
            rows_processed = self.db_manager.execute_sql(
                "SELECT COUNT(*) FROM stg_results WHERE lab_id IS NOT NULL"
            ).fetchone()[0]
            
            logger.info(f"Harmonization completed: {rows_processed} rows processed")
            
            return {
                "status": "success",
                "rows_processed": rows_processed,
                "lab_mappings_applied": len(lab_maps),
                "test_mappings_applied": len(test_maps)
            }
            
        except Exception as e:
            logger.error(f"Error in harmonization: {e}")
            raise
    
    async def seed_mapping_tables(self):
        """Seed mapping tables with default rules if empty"""
        try:
            # Check if lab mappings exist
            lab_count = self.db_manager.execute_sql(
                "SELECT COUNT(*) FROM ref_lab_map"
            ).fetchone()[0]
            
            if lab_count == 0:
                # Insert default lab mappings
                default_lab_maps = [
                    ("(?i).*lab.*1.*", "Lab1"),
                    ("(?i).*lab.*2.*", "Lab2"),
                    ("(?i).*lab.*3.*", "Lab3"),
                    ("(?i).*oac.*", "Eric"),
                    ("(?i).*pathology.*", "Pathology"),
                ]
                
                for pattern, canonical in default_lab_maps:
                    self.db_manager.execute_sql("""
                        INSERT INTO ref_lab_map (pattern, canonical_lab, notes)
                        VALUES (?, ?, 'Default mapping')
                    """, [pattern, canonical])
            
            # Check if test mappings exist
            test_count = self.db_manager.execute_sql(
                "SELECT COUNT(*) FROM ref_test_map"
            ).fetchone()[0]
            
            if test_count == 0:
                # Insert default test mappings
                default_test_maps = [
                    ("(?i)buprenorphine", "BUPRENORPHINE"),
                    ("(?i)rpr", "RPR"),
                    ("(?i)phago", "PHAGO"),
                    ("(?i).*cocaine.*", "COCAINE"),
                    ("(?i).*morphine.*", "MORPHINE"),
                ]
                
                for pattern, canonical in default_test_maps:
                    self.db_manager.execute_sql("""
                        INSERT INTO ref_test_map (pattern, canonical_test, notes)
                        VALUES (?, ?, 'Default mapping')
                    """, [pattern, canonical])
                    
        except Exception as e:
            logger.error(f"Error seeding mapping tables: {e}")
            raise
    
    async def aggregate_weekly_metrics(self) -> Dict[str, Any]:
        """Aggregate data into weekly metrics"""
        try:
            logger.info("Starting weekly aggregation")
            
            # Clear existing metrics for reprocessing
            self.db_manager.execute_sql("DELETE FROM fact_weekly_lab_metrics")
            
            # Insert weekly aggregated metrics
            aggregate_sql = """
            INSERT INTO fact_weekly_lab_metrics (
                lab_id,
                canonical_test,
                week_start,
                total_count,
                positive_count,
                negative_count,
                equivocal_count,
                uninterpreted_count,
                positivity_rate,
                equivocal_rate,
                updated_at
            )
            SELECT
                lab_id,
                canonical_test,
                date_trunc('week', result_date) AS week_start,
                COUNT(*) AS total_count,
                SUM(CASE WHEN result_flag = 'POS' THEN 1 ELSE 0 END) AS positive_count,
                SUM(CASE WHEN result_flag = 'NEG' THEN 1 ELSE 0 END) AS negative_count,
                SUM(CASE WHEN result_flag = 'EQUIV' THEN 1 ELSE 0 END) AS equivocal_count,
                SUM(CASE WHEN result_flag = 'UNINT' THEN 1 ELSE 0 END) AS uninterpreted_count,
                CAST(SUM(CASE WHEN result_flag = 'POS' THEN 1 ELSE 0 END) AS DOUBLE) / NULLIF(COUNT(*), 0) AS positivity_rate,
                CAST(SUM(CASE WHEN result_flag = 'EQUIV' THEN 1 ELSE 0 END) AS DOUBLE) / NULLIF(COUNT(*), 0) AS equivocal_rate,
                now() AS updated_at
            FROM stg_results
            WHERE lab_id IS NOT NULL AND canonical_test IS NOT NULL
            GROUP BY lab_id, canonical_test, date_trunc('week', result_date)
            """
            
            self.db_manager.execute_sql(aggregate_sql)
            
            rows_aggregated = self.db_manager.execute_sql(
                "SELECT COUNT(*) FROM fact_weekly_lab_metrics"
            ).fetchone()[0]
            
            logger.info(f"Weekly aggregation completed: {rows_aggregated} weekly records created")
            
            return {
                "status": "success",
                "rows_aggregated": rows_aggregated
            }
            
        except Exception as e:
            logger.error(f"Error in weekly aggregation: {e}")
            raise
    
    async def flag_outliers(self) -> Dict[str, Any]:
        """Flag values outside expected ranges"""
        try:
            logger.info("Starting outlier flagging")
            
            # Clear existing flags
            self.db_manager.execute_sql("DELETE FROM fact_weekly_flags")
            
            # Find outliers by comparing metrics with expected ranges
            flag_sql = """
            INSERT INTO fact_weekly_flags (
                lab_id,
                canonical_test,
                week_start,
                metric,
                value,
                exp_range_l,
                exp_range_h,
                deviation_pct_points,
                severity,
                created_at
            )
            SELECT 
                m.lab_id,
                m.canonical_test,
                m.week_start,
                r.metric,
                CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                     WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                     ELSE m.positivity_rate END as value,
                r.exp_range_l,
                r.exp_range_h,
                CASE 
                    WHEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                               WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                               ELSE m.positivity_rate END) < r.exp_range_l 
                         THEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                                    WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                                    ELSE m.positivity_rate END) - r.exp_range_l
                    WHEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                               WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                               ELSE m.positivity_rate END) > r.exp_range_h
                         THEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                                    WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                                    ELSE m.positivity_rate END) - r.exp_range_h
                    ELSE 0
                END as deviation_pct_points,
                CASE 
                    WHEN ABS(CASE 
                        WHEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                                   WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                                   ELSE m.positivity_rate END) < r.exp_range_l 
                             THEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                                        WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                                        ELSE m.positivity_rate END) - r.exp_range_l
                        WHEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                                   WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                                   ELSE m.positivity_rate END) > r.exp_range_h
                             THEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                                        WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                                        ELSE m.positivity_rate END) - r.exp_range_h
                        ELSE 0
                    END) > 0.02 THEN 'critical'
                    WHEN ABS(CASE 
                        WHEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                                   WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                                   ELSE m.positivity_rate END) < r.exp_range_l 
                             THEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                                        WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                                        ELSE m.positivity_rate END) - r.exp_range_l
                        WHEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                                   WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                                   ELSE m.positivity_rate END) > r.exp_range_h
                             THEN (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                                        WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                                        ELSE m.positivity_rate END) - r.exp_range_h
                        ELSE 0
                    END) > 0.01 THEN 'warn'
                    ELSE 'info'
                END as severity,
                now() as created_at
            FROM fact_weekly_lab_metrics m
            JOIN fact_weekly_expected_ranges r ON (
                m.lab_id = r.lab_id AND 
                m.canonical_test = r.canonical_test AND 
                m.week_start = r.week_start
            )
            WHERE 
                (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                      WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                      ELSE m.positivity_rate END) < r.exp_range_l 
                OR 
                (CASE WHEN r.metric = 'positivity_rate' THEN m.positivity_rate
                      WHEN r.metric = 'equivocal_rate' THEN m.equivocal_rate
                      ELSE m.positivity_rate END) > r.exp_range_h
            """
            
            self.db_manager.execute_sql(flag_sql)
            
            flags_created = self.db_manager.execute_sql(
                "SELECT COUNT(*) FROM fact_weekly_flags"
            ).fetchone()[0]
            
            critical_flags = self.db_manager.execute_sql(
                "SELECT COUNT(*) FROM fact_weekly_flags WHERE severity = 'critical'"
            ).fetchone()[0]
            
            logger.info(f"Flagging completed: {flags_created} flags created ({critical_flags} critical)")
            
            return {
                "status": "success",
                "flags_created": flags_created,
                "critical_flags": critical_flags
            }
            
        except Exception as e:
            logger.error(f"Error in flagging: {e}")
            raise
