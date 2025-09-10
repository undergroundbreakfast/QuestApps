import os
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
import psycopg2
from psycopg2.extras import RealDictCursor
import psycopg2.sql
import pandas as pd
from io import StringIO

logger = logging.getLogger(__name__)

class DatabaseManager:
    def __init__(self):
        self.db_url = os.getenv("DATABASE_URL")
        self.conn = None
        
    async def init_database(self):
        """Initialize database and create tables"""
        try:
            if not self.db_url:
                raise Exception("DATABASE_URL environment variable not set")
                
            self.conn = psycopg2.connect(self.db_url, cursor_factory=RealDictCursor)
            self.conn.autocommit = True
            
            # Read and execute schema
            with open("models.sql", "r") as f:
                schema_sql = f.read()
            
            with self.conn.cursor() as cursor:
                cursor.execute(schema_sql)
            
            logger.info("Database initialized successfully")
            
        except Exception as e:
            logger.error(f"Error initializing database: {e}")
            raise
    
    async def close(self):
        """Close database connection"""
        if self.conn:
            self.conn.close()
    
    async def test_connection(self):
        """Test database connection"""
        if not self.conn:
            raise Exception("Database not connected")
        
        with self.conn.cursor() as cursor:
            cursor.execute("SELECT 1")
            result = cursor.fetchone()
            if result and result[0] != 1:
                raise Exception("Database connection test failed")
    
    async def insert_staging_data(self, df: pd.DataFrame) -> int:
        """Insert data into staging table"""
        try:
            if not self.conn:
                raise Exception("Database not connected")
                
            # Clean and prepare data
            df['result_date'] = pd.to_datetime(df['result_date']).dt.date
            df = df.fillna('')
            
            with self.conn.cursor() as cursor:
                # Clear existing data for POC
                cursor.execute("DELETE FROM stg_results")
                
                # Use pandas to_sql equivalent with psycopg2
                # Convert DataFrame to CSV in memory and use COPY
                csv_buffer = StringIO()
                df.to_csv(csv_buffer, index=False, header=False)
                csv_buffer.seek(0)
                
                # Copy data into staging table
                cursor.copy_from(
                    csv_buffer,
                    'stg_results',
                    columns=list(df.columns),
                    sep=','
                )
                
                # Get count
                cursor.execute("SELECT COUNT(*) FROM stg_results")
                result = cursor.fetchone()
                count = result[0] if result else 0
                logger.info(f"Inserted {count} rows into staging")
                
                return count
            
        except Exception as e:
            logger.error(f"Error inserting staging data: {e}")
            raise
    
    async def get_staging_count(self) -> int:
        """Get count of staging records"""
        try:
            if not self.conn:
                return 0
            with self.conn.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) FROM stg_results")
                result = cursor.fetchone()
                return result[0] if result else 0
        except Exception as e:
            logger.error(f"Error getting staging count: {e}")
            return 0
    
    async def get_total_labs(self) -> int:
        """Get total number of unique labs"""
        try:
            if not self.conn:
                return 0
            with self.conn.cursor() as cursor:
                cursor.execute("SELECT COUNT(DISTINCT lab_id) FROM fact_weekly_lab_metrics")
                result = cursor.fetchone()
                return result[0] if result else 0
        except Exception as e:
            logger.error(f"Error getting total labs: {e}")
            return 0
    
    async def get_total_tests(self) -> int:
        """Get total number of unique tests"""
        try:
            if not self.conn:
                return 0
            with self.conn.cursor() as cursor:
                cursor.execute("SELECT COUNT(DISTINCT canonical_test) FROM fact_weekly_lab_metrics")
                result = cursor.fetchone()
                return result[0] if result else 0
        except Exception as e:
            logger.error(f"Error getting total tests: {e}")
            return 0
    
    async def get_current_week_flags(self) -> List[Dict]:
        """Get flags for current week"""
        try:
            if not self.conn:
                return []
            current_week = datetime.now().date() - timedelta(days=datetime.now().weekday())
            
            with self.conn.cursor() as cursor:
                cursor.execute("""
                    SELECT * FROM fact_weekly_flags 
                    WHERE week_start >= %s
                    ORDER BY severity DESC, deviation_pct_points DESC
                """, (current_week,))
                
                result = cursor.fetchall()
                columns = [desc[0] for desc in cursor.description] if cursor.description else []
                return [dict(zip(columns, row)) for row in result]
            
        except Exception as e:
            logger.error(f"Error getting current week flags: {e}")
            return []
    
    async def get_all_labs(self) -> List[str]:
        """Get list of all labs"""
        try:
            if not self.conn:
                return []
            with self.conn.cursor() as cursor:
                cursor.execute("SELECT DISTINCT lab_id FROM fact_weekly_lab_metrics ORDER BY lab_id")
                result = cursor.fetchall()
                return [row[0] for row in result]
        except Exception as e:
            logger.error(f"Error getting labs: {e}")
            return []
    
    async def get_all_tests(self) -> List[str]:
        """Get list of all tests"""
        try:
            if not self.conn:
                return []
            with self.conn.cursor() as cursor:
                cursor.execute("SELECT DISTINCT canonical_test FROM fact_weekly_lab_metrics ORDER BY canonical_test")
                result = cursor.fetchall()
                return [row[0] for row in result]
        except Exception as e:
            logger.error(f"Error getting tests: {e}")
            return []
    
    async def get_trend_data(self, lab_id: str, test: str) -> Dict:
        """Get trend data for charting"""
        try:
            # Get metrics and bands
            metrics_sql = """
            SELECT 
                week_start,
                positivity_rate,
                total_count
            FROM fact_weekly_lab_metrics 
            WHERE lab_id = %s AND canonical_test = %s
            ORDER BY week_start
            """
            
            bands_sql = """
            SELECT 
                week_start,
                exp_range_l,
                exp_range_h
            FROM fact_weekly_expected_ranges
            WHERE lab_id = %s AND canonical_test = %s AND metric = 'positivity_rate'
            ORDER BY week_start
            """
            
            flags_sql = """
            SELECT week_start, severity
            FROM fact_weekly_flags
            WHERE lab_id = %s AND canonical_test = %s AND metric = 'positivity_rate'
            """
            
            if not self.conn:
                return {}
            
            with self.conn.cursor() as cursor:
                cursor.execute(metrics_sql, (lab_id, test))
                metrics_result = cursor.fetchall()
                
                cursor.execute(bands_sql, (lab_id, test))
                bands_result = cursor.fetchall()
                
                cursor.execute(flags_sql, (lab_id, test))
                flags_result = cursor.fetchall()
            
            # Convert to format suitable for Chart.js
            dates = [str(row[0]) for row in metrics_result]
            values = [float(row[1]) if row[1] is not None else None for row in metrics_result]
            counts = [int(row[2]) for row in metrics_result]
            
            bands_dict = {str(row[0]): (float(row[1]), float(row[2])) for row in bands_result}
            flags_dict = {str(row[0]): row[1] for row in flags_result}
            
            lower_bounds = [bands_dict.get(date, (None, None))[0] for date in dates]
            upper_bounds = [bands_dict.get(date, (None, None))[1] for date in dates]
            
            return {
                "dates": dates,
                "values": values,
                "counts": counts,
                "lower_bounds": lower_bounds,
                "upper_bounds": upper_bounds,
                "flags": flags_dict
            }
            
        except Exception as e:
            logger.error(f"Error getting trend data: {e}")
            return {}
    
    async def get_heatmap_data(self, test: str, month: Optional[str] = None) -> Dict:
        """Get heatmap data for visualization"""
        try:
            where_clause = "WHERE canonical_test = %s"
            params = [test]
            
            if month:
                where_clause += " AND to_char(week_start, 'YYYY-MM') = %s"
                params.append(month)
            
            if not self.conn:
                return {}
                
            sql = f"""
            SELECT 
                lab_id,
                week_start,
                positivity_rate,
                CASE WHEN f.lab_id IS NOT NULL THEN 1 ELSE 0 END as is_flagged
            FROM fact_weekly_lab_metrics m
            LEFT JOIN fact_weekly_flags f ON (
                m.lab_id = f.lab_id AND 
                m.canonical_test = f.canonical_test AND 
                m.week_start = f.week_start AND
                f.metric = 'positivity_rate'
            )
            {where_clause}
            ORDER BY lab_id, week_start
            """
            
            with self.conn.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                result = cursor.fetchall()
            
            # Process for heatmap
            labs = list(set(row[0] for row in result))
            weeks = list(set(str(row[1]) for row in result))
            labs.sort()
            weeks.sort()
            
            data = []
            for i, lab in enumerate(labs):
                for j, week in enumerate(weeks):
                    # Find matching record
                    record = next((r for r in result if r[0] == lab and str(r[1]) == week), None)
                    if record:
                        data.append({
                            'x': j,
                            'y': i,
                            'v': float(record[2]) if record[2] is not None else 0,
                            'flagged': bool(record[3])
                        })
            
            return {
                "data": data,
                "labs": labs,
                "weeks": weeks
            }
            
        except Exception as e:
            logger.error(f"Error getting heatmap data: {e}")
            return {}
    
    async def get_all_flags(self) -> List[Dict]:
        """Get all flags for table display"""
        try:
            sql = """
            SELECT 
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
            FROM fact_weekly_flags
            ORDER BY created_at DESC, severity DESC, deviation_pct_points DESC
            """
            
            if not self.conn:
                return []
            
            with self.conn.cursor() as cursor:
                cursor.execute(sql)
                result = cursor.fetchall()
                columns = ['lab_id', 'canonical_test', 'week_start', 'metric', 'value', 
                          'exp_range_l', 'exp_range_h', 'deviation_pct_points', 'severity', 'created_at']
                
                return [dict(zip(columns, row)) for row in result]
            
        except Exception as e:
            logger.error(f"Error getting all flags: {e}")
            return []
    
    async def get_weekly_metrics(self, lab: Optional[str] = None, test: Optional[str] = None,
                               start_date: Optional[str] = None, end_date: Optional[str] = None) -> List[Dict]:
        """Get weekly metrics with filters"""
        try:
            where_conditions = []
            params = []
            
            if lab:
                where_conditions.append("lab_id = %s")
                params.append(lab)
            if test:
                where_conditions.append("canonical_test = %s")
                params.append(test)
            if start_date:
                where_conditions.append("week_start >= %s")
                params.append(start_date)
            if end_date:
                where_conditions.append("week_start <= %s")
                params.append(end_date)
            
            where_clause = "WHERE " + " AND ".join(where_conditions) if where_conditions else ""
            
            sql = f"""
            SELECT * FROM fact_weekly_lab_metrics
            {where_clause}
            ORDER BY week_start DESC, lab_id, canonical_test
            """
            
            if not self.conn:
                return []
            
            with self.conn.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                result = cursor.fetchall()
                columns = [desc[0] for desc in cursor.description] if cursor.description else []
                
                return [dict(zip(columns, row)) for row in result]
            
        except Exception as e:
            logger.error(f"Error getting weekly metrics: {e}")
            return []
    
    async def get_flags(self, lab: Optional[str] = None, test: Optional[str] = None,
                       severity: Optional[str] = None) -> List[Dict]:
        """Get flags with filters"""
        try:
            where_conditions = []
            params = []
            
            if lab:
                where_conditions.append("lab_id = ?")
                params.append(lab)
            if test:
                where_conditions.append("canonical_test = ?")
                params.append(test)
            if severity:
                where_conditions.append("severity = ?")
                params.append(severity)
            
            where_clause = "WHERE " + " AND ".join(where_conditions) if where_conditions else ""
            
            sql = f"""
            SELECT * FROM fact_weekly_flags
            {where_clause}
            ORDER BY created_at DESC, severity DESC
            """
            
            if not self.conn:
                return []
            result = self.conn.execute(sql, params).fetchall()
            columns = [desc[0] for desc in self.conn.description] if self.conn.description else []
            
            return [dict(zip(columns, row)) for row in result]
            
        except Exception as e:
            logger.error(f"Error getting flags: {e}")
            return []
    
    async def get_expected_ranges(self, lab: Optional[str] = None, test: Optional[str] = None) -> List[Dict]:
        """Get expected ranges with filters"""
        try:
            where_conditions = []
            params = []
            
            if lab:
                where_conditions.append("lab_id = ?")
                params.append(lab)
            if test:
                where_conditions.append("canonical_test = ?")
                params.append(test)
            
            where_clause = "WHERE " + " AND ".join(where_conditions) if where_conditions else ""
            
            sql = f"""
            SELECT * FROM fact_weekly_expected_ranges
            {where_clause}
            ORDER BY week_start DESC, lab_id, canonical_test
            """
            
            if not self.conn:
                return []
            result = self.conn.execute(sql, params).fetchall()
            columns = [desc[0] for desc in self.conn.description] if self.conn.description else []
            
            return [dict(zip(columns, row)) for row in result]
            
        except Exception as e:
            logger.error(f"Error getting expected ranges: {e}")
            return []
    
    async def get_etl_logs(self) -> List[Dict]:
        """Get ETL execution logs"""
        try:
            sql = """
            SELECT * FROM etl_log
            ORDER BY started_at DESC
            LIMIT 20
            """
            
            result = self.conn.execute(sql).fetchall()
            columns = [desc[0] for desc in self.conn.description]
            
            return [dict(zip(columns, row)) for row in result]
            
        except Exception as e:
            logger.error(f"Error getting ETL logs: {e}")
            return []
    
    def execute_sql(self, sql: str, params: List = None) -> Any:
        """Execute raw SQL"""
        try:
            if params:
                return self.conn.execute(sql, params)
            else:
                return self.conn.execute(sql)
        except Exception as e:
            logger.error(f"Error executing SQL: {e}")
            raise
