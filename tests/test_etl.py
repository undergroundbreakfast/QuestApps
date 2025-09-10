"""
Test suite for Lab QA IQR Monitoring ETL processes
"""

import pytest
import asyncio
import pandas as pd
from datetime import datetime, timedelta
from unittest.mock import Mock, patch, MagicMock
import numpy as np

# Import ETL components
from etl import ETLProcessor
from bands import BandsCalculator
from alerts import AlertManager
from seed_demo import DemoDataGenerator
from database import DatabaseManager

class TestETLProcessor:
    """Test ETL processing functionality"""
    
    @pytest.fixture(autouse=True)
    def setup_method(self):
        """Setup for each test method"""
        self.mock_db = Mock(spec=DatabaseManager)
        self.config = {
            'window_weeks': 52,
            'm_iqr': 2.0,
            'metrics': ['positivity_rate'],
            'severity_thresholds': {'warn': 0.01, 'critical': 0.02}
        }
        self.etl_processor = ETLProcessor(self.mock_db, self.config)

    @pytest.mark.asyncio
    async def test_full_pipeline(self):
        """Test complete ETL pipeline execution"""
        # Mock all the pipeline steps
        with patch.object(self.etl_processor, 'harmonize_data') as mock_harmonize, \
             patch.object(self.etl_processor, 'aggregate_weekly_metrics') as mock_aggregate, \
             patch.object(self.etl_processor.bands_calculator, 'compute_expected_ranges') as mock_bands, \
             patch.object(self.etl_processor, 'flag_outliers') as mock_flags, \
             patch.object(self.etl_processor.alert_manager, 'send_alerts') as mock_alerts:
            
            mock_harmonize.return_value = {'status': 'success', 'rows_processed': 1000}
            mock_aggregate.return_value = {'status': 'success', 'rows_aggregated': 100}
            mock_bands.return_value = {'status': 'success', 'ranges_computed': 50}
            mock_flags.return_value = {'status': 'success', 'flags_created': 5}
            mock_alerts.return_value = {'status': 'success', 'alerts_sent': 2}
            
            result = await self.etl_processor.run_full_pipeline()
            
            assert result['status'] == 'success'
            assert 'job_id' in result
            assert 'duration_seconds' in result
            assert result['harmonize']['rows_processed'] == 1000
            assert result['aggregate']['rows_aggregated'] == 100

    @pytest.mark.asyncio
    async def test_harmonize_data(self):
        """Test data harmonization process"""
        # Mock database responses
        self.mock_db.execute_sql.return_value.fetchall.side_effect = [
            [('(?i).*lab.*1.*', 'Lab1'), ('(?i).*oac.*', 'Eric')],  # lab_maps
            [('(?i)buprenorphine', 'BUPRENORPHINE'), ('(?i)rpr', 'RPR')]  # test_maps
        ]
        self.mock_db.execute_sql.return_value.fetchone.return_value = [500]  # row count
        
        with patch.object(self.etl_processor, 'seed_mapping_tables'):
            result = await self.etl_processor.harmonize_data()
            
            assert result['status'] == 'success'
            assert result['rows_processed'] == 500
            assert result['lab_mappings_applied'] == 2
            assert result['test_mappings_applied'] == 2

    @pytest.mark.asyncio
    async def test_aggregate_weekly_metrics(self):
        """Test weekly aggregation process"""
        self.mock_db.execute_sql.return_value.fetchone.return_value = [75]  # aggregated rows
        
        result = await self.etl_processor.aggregate_weekly_metrics()
        
        assert result['status'] == 'success'
        assert result['rows_aggregated'] == 75
        
        # Verify that the aggregation SQL was executed
        self.mock_db.execute_sql.assert_called()

    @pytest.mark.asyncio
    async def test_flag_outliers(self):
        """Test outlier flagging process"""
        self.mock_db.execute_sql.return_value.fetchone.side_effect = [
            [10],  # total flags
            [3]    # critical flags
        ]
        
        result = await self.etl_processor.flag_outliers()
        
        assert result['status'] == 'success'
        assert result['flags_created'] == 10
        assert result['critical_flags'] == 3

    def test_etl_error_handling(self):
        """Test ETL error handling"""
        with patch.object(self.etl_processor, 'harmonize_data') as mock_harmonize:
            mock_harmonize.side_effect = Exception("Database connection failed")
            
            with pytest.raises(Exception):
                asyncio.run(self.etl_processor.run_full_pipeline())

class TestBandsCalculator:
    """Test IQR bands calculation functionality"""
    
    @pytest.fixture(autouse=True)
    def setup_method(self):
        """Setup for each test method"""
        self.mock_db = Mock(spec=DatabaseManager)
        self.config = {'window_weeks': 52, 'm_iqr': 2.0, 'metrics': ['positivity_rate']}
        self.bands_calculator = BandsCalculator(self.mock_db, self.config)

    @pytest.mark.asyncio
    async def test_compute_expected_ranges(self):
        """Test expected ranges computation"""
        # Mock combinations data
        self.mock_db.execute_sql.return_value.fetchall.return_value = [
            ('Lab1', 'BUPRENORPHINE', '2024-01-01'),
            ('Lab1', 'RPR', '2024-01-01'),
            ('Lab2', 'BUPRENORPHINE', '2024-01-01')
        ]
        
        with patch.object(self.bands_calculator, '_compute_metric_ranges') as mock_compute:
            mock_compute.return_value = 3
            
            result = await self.bands_calculator.compute_expected_ranges()
            
            assert result['status'] == 'success'
            assert result['ranges_computed'] == 3
            assert result['window_weeks'] == 52
            assert result['m_iqr'] == 2.0

    @pytest.mark.asyncio
    async def test_compute_iqr(self):
        """Test IQR calculation for specific data"""
        # Mock historical data
        historical_data = [(0.1,), (0.12,), (0.15,), (0.18,), (0.20,), (0.22,), (0.25,)]
        self.mock_db.execute_sql.return_value.fetchall.return_value = historical_data
        self.mock_db.execute_sql.return_value.fetchone.return_value = (0.15, 0.22)  # q1, q3
        
        result = await self.bands_calculator._compute_iqr(
            'Lab1', 'BUPRENORPHINE', '2024-01-01', 'positivity_rate', 52
        )
        
        assert result is not None
        q1, q3, iqr = result
        assert q1 == 0.15
        assert q3 == 0.22
        assert iqr == 0.07

    @pytest.mark.asyncio
    async def test_compute_iqr_insufficient_data(self):
        """Test IQR calculation with insufficient data"""
        # Mock insufficient historical data (less than 4 points)
        self.mock_db.execute_sql.return_value.fetchall.return_value = [(0.1,), (0.12,)]
        
        result = await self.bands_calculator._compute_iqr(
            'Lab1', 'BUPRENORPHINE', '2024-01-01', 'positivity_rate', 52
        )
        
        assert result is None

    def test_calculate_percentile(self):
        """Test percentile calculation utility"""
        values = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
        
        q1 = self.bands_calculator.calculate_percentile(values, 0.25)
        q3 = self.bands_calculator.calculate_percentile(values, 0.75)
        
        assert abs(q1 - 3.25) < 0.1  # Approximate Q1
        assert abs(q3 - 7.75) < 0.1  # Approximate Q3

    def test_calculate_percentile_edge_cases(self):
        """Test percentile calculation edge cases"""
        # Empty list
        result = self.bands_calculator.calculate_percentile([], 0.5)
        assert result == 0.0
        
        # Single value
        result = self.bands_calculator.calculate_percentile([5.0], 0.5)
        assert result == 5.0

class TestAlertManager:
    """Test alert management functionality"""
    
    @pytest.fixture(autouse=True)
    def setup_method(self):
        """Setup for each test method"""
        self.config = {
            'slack_webhook_url': 'https://hooks.slack.com/test'
        }
        self.alert_manager = AlertManager(self.config)

    @pytest.mark.asyncio
    async def test_send_alerts_no_flags(self):
        """Test alert sending with no critical flags"""
        with patch.object(self.alert_manager, '_get_critical_flags') as mock_get:
            mock_get.return_value = []
            
            result = await self.alert_manager.send_alerts()
            
            assert result['status'] == 'success'
            assert result['alerts_sent'] == 0

    @pytest.mark.asyncio
    async def test_send_alerts_with_flags(self):
        """Test alert sending with critical flags"""
        mock_flags = [
            {
                'lab_id': 'Lab1',
                'canonical_test': 'BUPRENORPHINE',
                'week_start': '2024-01-01',
                'severity': 'critical',
                'value': 0.25,
                'exp_range_h': 0.15,
                'deviation_pct_points': 0.10
            }
        ]
        
        with patch.object(self.alert_manager, '_get_critical_flags') as mock_get, \
             patch.object(self.alert_manager, '_send_lab_test_alert') as mock_send:
            
            mock_get.return_value = mock_flags
            mock_send.return_value = True
            
            result = await self.alert_manager.send_alerts()
            
            assert result['status'] == 'success'
            assert result['alerts_sent'] == 1

    def test_format_alert_message(self):
        """Test alert message formatting"""
        flags = [
            {
                'week_start': '2024-01-01',
                'metric': 'positivity_rate',
                'value': 0.25,
                'exp_range_l': 0.05,
                'exp_range_h': 0.15,
                'deviation_pct_points': 0.10
            }
        ]
        
        message = self.alert_manager._format_alert_message('Lab1', 'BUPRENORPHINE', flags)
        
        assert 'Lab1' in message
        assert 'BUPRENORPHINE' in message
        assert 'Critical Quality Alert' in message
        assert '0.250' in message  # Formatted value

    @pytest.mark.asyncio
    async def test_slack_alert_success(self):
        """Test successful Slack alert sending"""
        mock_response = Mock()
        mock_response.status_code = 200
        
        with patch('requests.post') as mock_post, \
             patch.dict('os.environ', {'SLACK_WEBHOOK_URL': 'https://hooks.slack.com/test'}):
            
            mock_post.return_value = mock_response
            
            result = await self.alert_manager._send_slack_alert("Test message", [])
            
            assert result is True
            mock_post.assert_called_once()

    @pytest.mark.asyncio
    async def test_slack_alert_failure(self):
        """Test failed Slack alert sending"""
        mock_response = Mock()
        mock_response.status_code = 400
        mock_response.text = "Bad Request"
        
        with patch('requests.post') as mock_post, \
             patch.dict('os.environ', {'SLACK_WEBHOOK_URL': 'https://hooks.slack.com/test'}):
            
            mock_post.return_value = mock_response
            
            result = await self.alert_manager._send_slack_alert("Test message", [])
            
            assert result is False

class TestDemoDataGenerator:
    """Test demo data generation functionality"""
    
    @pytest.fixture(autouse=True)
    def setup_method(self):
        """Setup for each test method"""
        self.mock_db = Mock(spec=DatabaseManager)
        self.config = {
            'demo_generator': {
                'labs': 3,
                'tests': ['BUPRENORPHINE', 'RPR', 'PHAGO']
            }
        }
        self.demo_generator = DemoDataGenerator(self.mock_db, self.config)

    @pytest.mark.asyncio
    async def test_generate_demo_data(self):
        """Test demo data generation"""
        self.mock_db.insert_staging_data.return_value = 5000
        
        result = await self.demo_generator.generate_demo_data()
        
        assert result == 5000
        self.mock_db.execute_sql.assert_called_with("DELETE FROM stg_results")
        self.mock_db.insert_staging_data.assert_called_once()

    def test_get_daily_test_count(self):
        """Test daily test count calculation"""
        # Test weekday
        weekday = datetime(2024, 1, 1)  # Monday
        count = self.demo_generator._get_daily_test_count('BUPRENORPHINE', weekday)
        assert count > 0
        
        # Test weekend
        weekend = datetime(2024, 1, 6)  # Saturday
        weekend_count = self.demo_generator._get_daily_test_count('BUPRENORPHINE', weekend)
        assert weekend_count < count  # Should be lower on weekends

    def test_generate_test_result(self):
        """Test individual test result generation"""
        test_date = datetime(2024, 1, 1)
        result = self.demo_generator._generate_test_result('Lab1', 'BUPRENORPHINE', test_date)
        
        assert result['lab_name_raw'] == 'Lab1'
        assert result['result_name'] == 'BUPRENORPHINE'
        assert result['result_date'] == '2024-01-01'
        assert result['result_flag'] in ['POS', 'NEG', 'EQUIV', 'UNINT']
        assert 'order_code' in result

    def test_base_positivity_rates(self):
        """Test base positivity rate settings"""
        rate_bup = self.demo_generator._get_base_positivity_rate('BUPRENORPHINE')
        rate_rpr = self.demo_generator._get_base_positivity_rate('RPR')
        rate_unknown = self.demo_generator._get_base_positivity_rate('UNKNOWN_TEST')
        
        assert 0 < rate_bup < 1
        assert 0 < rate_rpr < 1
        assert rate_unknown == 0.10  # Default rate

    def test_trend_factor_calculation(self):
        """Test trend factor calculation"""
        test_date = datetime(2024, 6, 15)  # Mid-year
        factor = self.demo_generator._get_trend_factor('BUPRENORPHINE', test_date)
        
        assert 0.5 <= factor <= 2.0  # Should be within bounds

    def test_lab_factor_consistency(self):
        """Test lab factor consistency"""
        # Same lab/test should give same factor
        factor1 = self.demo_generator._get_lab_factor('Lab1', 'BUPRENORPHINE')
        factor2 = self.demo_generator._get_lab_factor('Lab1', 'BUPRENORPHINE')
        
        assert factor1 == factor2
        
        # Different labs should give different factors
        factor3 = self.demo_generator._get_lab_factor('Lab2', 'BUPRENORPHINE')
        assert factor1 != factor3

    def test_loinc_code_mapping(self):
        """Test LOINC code mapping"""
        loinc_bup = self.demo_generator._get_loinc_code('BUPRENORPHINE')
        loinc_rpr = self.demo_generator._get_loinc_code('RPR')
        loinc_unknown = self.demo_generator._get_loinc_code('UNKNOWN_TEST')
        
        assert loinc_bup == '3397-7'
        assert loinc_rpr == '20507-0'
        assert loinc_unknown == '99999-9'  # Default

@pytest.mark.integration
class TestETLIntegration:
    """Integration tests for ETL processes"""
    
    def test_data_flow_integrity(self):
        """Test that data flows correctly through ETL stages"""
        # This would require a test database setup
        # For now, we'll test the structure exists
        assert hasattr(ETLProcessor, 'run_full_pipeline')
        assert hasattr(BandsCalculator, 'compute_expected_ranges')
        assert hasattr(AlertManager, 'send_alerts')

    def test_configuration_validation(self):
        """Test that configuration is properly validated"""
        valid_config = {
            'window_weeks': 52,
            'm_iqr': 2.0,
            'metrics': ['positivity_rate']
        }
        
        # Should not raise any exceptions
        etl = ETLProcessor(Mock(), valid_config)
        bands = BandsCalculator(Mock(), valid_config)
        
        assert etl.config['window_weeks'] == 52
        assert bands.config['m_iqr'] == 2.0

if __name__ == "__main__":
    pytest.main([__file__])
