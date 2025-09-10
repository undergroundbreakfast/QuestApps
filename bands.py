import logging
from typing import Dict, Any, List
from datetime import datetime, timedelta

from database import DatabaseManager

logger = logging.getLogger(__name__)

class BandsCalculator:
    def __init__(self, db_manager: DatabaseManager, config: Dict[str, Any]):
        self.db_manager = db_manager
        self.config = config
        
    async def compute_expected_ranges(self) -> Dict[str, Any]:
        """Compute expected ranges using IQR methodology"""
        try:
            logger.info("Starting expected ranges computation")
            
            # Get configuration parameters
            window_weeks = self.config.get('window_weeks', 104)  # ~24 months
            m_iqr = self.config.get('m_iqr', 2.0)
            metrics = self.config.get('metrics', ['positivity_rate'])
            
            # Clear existing ranges
            self.db_manager.execute_sql("DELETE FROM fact_weekly_expected_ranges")
            
            ranges_computed = 0
            
            for metric in metrics:
                ranges_computed += await self._compute_metric_ranges(metric, window_weeks, m_iqr)
            
            logger.info(f"Expected ranges computation completed: {ranges_computed} ranges computed")
            
            return {
                "status": "success",
                "ranges_computed": ranges_computed,
                "window_weeks": window_weeks,
                "m_iqr": m_iqr,
                "metrics": metrics
            }
            
        except Exception as e:
            logger.error(f"Error computing expected ranges: {e}")
            raise
    
    async def _compute_metric_ranges(self, metric: str, window_weeks: int, m_iqr: float) -> int:
        """Compute expected ranges for a specific metric"""
        try:
            # Get all unique combinations of lab_id, canonical_test, and week_start
            combinations_sql = """
            SELECT DISTINCT lab_id, canonical_test, week_start
            FROM fact_weekly_lab_metrics
            ORDER BY lab_id, canonical_test, week_start
            """
            
            combinations = self.db_manager.execute_sql(combinations_sql).fetchall()
            ranges_computed = 0
            
            for lab_id, canonical_test, week_start in combinations:
                # Compute IQR for this combination
                iqr_result = await self._compute_iqr(
                    lab_id, canonical_test, week_start, metric, window_weeks
                )
                
                if iqr_result:
                    q1, q3, iqr = iqr_result
                    
                    # Calculate expected range bounds
                    exp_range_l = max(q1 - 1.5 * iqr * m_iqr, 0)
                    exp_range_h = min(q3 + 1.5 * iqr * m_iqr, 1)
                    
                    # Insert the computed range
                    self.db_manager.execute_sql("""
                        INSERT INTO fact_weekly_expected_ranges (
                            lab_id, canonical_test, week_start,
                            q1, q3, iqr, exp_range_l, exp_range_h,
                            window_weeks, m_iqr, metric
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, [
                        lab_id, canonical_test, week_start,
                        q1, q3, iqr, exp_range_l, exp_range_h,
                        window_weeks, m_iqr, metric
                    ])
                    
                    ranges_computed += 1
            
            return ranges_computed
            
        except Exception as e:
            logger.error(f"Error computing metric ranges for {metric}: {e}")
            raise
    
    async def _compute_iqr(self, lab_id: str, canonical_test: str, week_start: str, 
                          metric: str, window_weeks: int) -> tuple:
        """Compute IQR for a specific lab/test/week combination"""
        try:
            # Get historical data for the rolling window
            # Look back window_weeks from the current week_start
            window_start = datetime.strptime(week_start, '%Y-%m-%d') - timedelta(weeks=window_weeks)
            
            metric_column = metric  # positivity_rate or equivocal_rate
            
            historical_sql = f"""
            SELECT {metric_column}
            FROM fact_weekly_lab_metrics
            WHERE lab_id = ? 
              AND canonical_test = ?
              AND week_start >= ?
              AND week_start < ?
              AND {metric_column} IS NOT NULL
            ORDER BY {metric_column}
            """
            
            historical_data = self.db_manager.execute_sql(historical_sql, [
                lab_id, canonical_test, window_start.strftime('%Y-%m-%d'), week_start
            ]).fetchall()
            
            if len(historical_data) < 4:  # Need at least 4 data points for meaningful IQR
                return None
            
            values = [row[0] for row in historical_data]
            
            # Calculate quartiles using DuckDB's quantile functions
            quantiles_sql = f"""
            SELECT 
                quantile_cont({metric_column}, 0.25) as q1,
                quantile_cont({metric_column}, 0.75) as q3
            FROM fact_weekly_lab_metrics
            WHERE lab_id = ? 
              AND canonical_test = ?
              AND week_start >= ?
              AND week_start < ?
              AND {metric_column} IS NOT NULL
            """
            
            quantile_result = self.db_manager.execute_sql(quantiles_sql, [
                lab_id, canonical_test, window_start.strftime('%Y-%m-%d'), week_start
            ]).fetchone()
            
            if not quantile_result or quantile_result[0] is None:
                return None
                
            q1, q3 = quantile_result
            iqr = q3 - q1
            
            return (float(q1), float(q3), float(iqr))
            
        except Exception as e:
            logger.error(f"Error computing IQR for {lab_id}/{canonical_test}/{week_start}: {e}")
            return None
    
    def calculate_percentile(self, values: List[float], percentile: float) -> float:
        """Calculate percentile from a list of values"""
        if not values:
            return 0.0
            
        sorted_values = sorted(values)
        n = len(sorted_values)
        
        if n == 1:
            return sorted_values[0]
        
        # Linear interpolation method
        index = percentile * (n - 1)
        lower_index = int(index)
        upper_index = min(lower_index + 1, n - 1)
        
        if lower_index == upper_index:
            return sorted_values[lower_index]
        
        weight = index - lower_index
        return sorted_values[lower_index] * (1 - weight) + sorted_values[upper_index] * weight
