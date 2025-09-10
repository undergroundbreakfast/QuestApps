"""
Test suite for Lab QA IQR Monitoring API endpoints
"""

import pytest
import asyncio
import json
import io
import pandas as pd
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock

# Import the application
from app import app
from database import DatabaseManager
from etl import ETLProcessor
from seed_demo import DemoDataGenerator

# Test client
client = TestClient(app)

class TestAPI:
    """Test class for API endpoints"""
    
    @pytest.fixture(autouse=True)
    def setup_method(self):
        """Setup for each test method"""
        self.admin_key = "test_admin_key"
        self.headers = {"X-Admin-Key": self.admin_key}
        
    def test_health_check(self):
        """Test health check endpoint"""
        response = client.get("/healthz")
        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "timestamp" in data

    def test_home_page(self):
        """Test home page loads"""
        response = client.get("/")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]

    def test_trend_page(self):
        """Test trend page loads"""
        response = client.get("/trend")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]

    def test_heatmap_page(self):
        """Test heatmap page loads"""
        response = client.get("/heatmap")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]

    def test_flags_page(self):
        """Test flags page loads"""
        response = client.get("/flags")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]

    def test_admin_page(self):
        """Test admin page loads"""
        response = client.get("/admin")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]

    def test_admin_authentication_required(self):
        """Test that admin endpoints require authentication"""
        # Test without auth header
        response = client.post("/api/run-etl")
        assert response.status_code == 401
        
        # Test with wrong auth header
        response = client.post("/api/run-etl", headers={"X-Admin-Key": "wrong_key"})
        assert response.status_code == 401

    def test_csv_upload_validation(self):
        """Test CSV upload validation"""
        # Test with non-CSV file
        response = client.post(
            "/api/upload",
            headers=self.headers,
            files={"file": ("test.txt", io.StringIO("not a csv"), "text/plain")}
        )
        assert response.status_code == 400
        assert "must be a CSV" in response.json()["detail"]

    def test_csv_upload_missing_columns(self):
        """Test CSV upload with missing required columns"""
        # Create CSV with missing columns
        csv_data = "col1,col2\nvalue1,value2\n"
        csv_file = io.StringIO(csv_data)
        
        response = client.post(
            "/api/upload",
            headers=self.headers,
            files={"file": ("test.csv", csv_file, "text/csv")}
        )
        assert response.status_code == 400
        assert "Missing columns" in response.json()["detail"]

    def test_csv_upload_valid(self):
        """Test valid CSV upload"""
        # Create valid CSV data
        csv_data = """lab_system_acn,lab_name_raw,order_code,result_name,result_value,result_flag,result_date,loinc_code
LAB1_SYS,Lab1,ORD123,BUPRENORPHINE,POSITIVE,POS,2024-01-01,3397-7
LAB2_SYS,Lab2,ORD124,RPR,NEGATIVE,NEG,2024-01-01,20507-0
"""
        csv_file = io.StringIO(csv_data)
        
        with patch('app.db_manager.insert_staging_data') as mock_insert:
            mock_insert.return_value = 2
            
            response = client.post(
                "/api/upload",
                headers=self.headers,
                files={"file": ("test.csv", csv_file, "text/csv")}
            )
            
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "success"
            assert "2 rows" in data["message"]

    def test_generate_demo_data(self):
        """Test demo data generation"""
        with patch('app.demo_generator.generate_demo_data') as mock_generate:
            mock_generate.return_value = 1000
            
            response = client.post("/api/generate-demo", headers=self.headers)
            
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "success"
            assert "1000 demo records" in data["message"]

    def test_run_etl(self):
        """Test ETL execution"""
        mock_result = {
            "job_id": "test-job-123",
            "status": "success",
            "duration_seconds": 30.5
        }
        
        with patch('app.etl_processor.run_full_pipeline') as mock_etl:
            mock_etl.return_value = mock_result
            
            response = client.post("/api/run-etl", headers=self.headers)
            
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "success"
            assert "details" in data

    def test_weekly_metrics_api(self):
        """Test weekly metrics API"""
        mock_metrics = [
            {
                "lab_id": "Lab1",
                "canonical_test": "BUPRENORPHINE",
                "week_start": "2024-01-01",
                "total_count": 100,
                "positive_count": 15,
                "positivity_rate": 0.15
            }
        ]
        
        with patch('app.db_manager.get_weekly_metrics') as mock_get:
            mock_get.return_value = mock_metrics
            
            response = client.get("/api/metrics/weekly")
            
            assert response.status_code == 200
            data = response.json()
            assert len(data) == 1
            assert data[0]["lab_id"] == "Lab1"

    def test_weekly_metrics_with_filters(self):
        """Test weekly metrics API with filters"""
        with patch('app.db_manager.get_weekly_metrics') as mock_get:
            mock_get.return_value = []
            
            response = client.get("/api/metrics/weekly?lab=Lab1&test=BUPRENORPHINE")
            
            assert response.status_code == 200
            # Verify the mock was called with correct parameters
            mock_get.assert_called_once()
            args = mock_get.call_args[1]
            assert args['lab'] == 'Lab1'
            assert args['test'] == 'BUPRENORPHINE'

    def test_flags_api(self):
        """Test flags API"""
        mock_flags = [
            {
                "lab_id": "Lab1",
                "canonical_test": "BUPRENORPHINE",
                "week_start": "2024-01-01",
                "severity": "critical",
                "value": 0.25,
                "exp_range_h": 0.15,
                "deviation_pct_points": 0.10
            }
        ]
        
        with patch('app.db_manager.get_flags') as mock_get:
            mock_get.return_value = mock_flags
            
            response = client.get("/api/flags")
            
            assert response.status_code == 200
            data = response.json()
            assert len(data) == 1
            assert data[0]["severity"] == "critical"

    def test_flags_with_filters(self):
        """Test flags API with filters"""
        with patch('app.db_manager.get_flags') as mock_get:
            mock_get.return_value = []
            
            response = client.get("/api/flags?severity=critical&lab=Lab1")
            
            assert response.status_code == 200
            # Verify filters were passed correctly
            mock_get.assert_called_once()
            args = mock_get.call_args[1]
            assert args['severity'] == 'critical'
            assert args['lab'] == 'Lab1'

    def test_bands_api(self):
        """Test expected ranges/bands API"""
        mock_bands = [
            {
                "lab_id": "Lab1",
                "canonical_test": "BUPRENORPHINE",
                "week_start": "2024-01-01",
                "exp_range_l": 0.05,
                "exp_range_h": 0.15,
                "q1": 0.08,
                "q3": 0.12,
                "iqr": 0.04
            }
        ]
        
        with patch('app.db_manager.get_expected_ranges') as mock_get:
            mock_get.return_value = mock_bands
            
            response = client.get("/api/bands")
            
            assert response.status_code == 200
            data = response.json()
            assert len(data) == 1
            assert data[0]["lab_id"] == "Lab1"

    def test_flags_export_csv(self):
        """Test flags CSV export"""
        mock_flags = [
            {
                "lab_id": "Lab1",
                "canonical_test": "BUPRENORPHINE",
                "week_start": "2024-01-01",
                "severity": "critical",
                "value": 0.25
            }
        ]
        
        with patch('app.db_manager.get_all_flags') as mock_get:
            mock_get.return_value = mock_flags
            
            response = client.get("/api/flags/export")
            
            assert response.status_code == 200
            assert response.headers["content-type"] == "text/csv; charset=utf-8"
            assert "attachment" in response.headers["content-disposition"]

    def test_error_handling(self):
        """Test API error handling"""
        with patch('app.db_manager.get_weekly_metrics') as mock_get:
            mock_get.side_effect = Exception("Database error")
            
            response = client.get("/api/metrics/weekly")
            
            assert response.status_code == 500
            data = response.json()
            assert "Database error" in data["detail"]

    def test_trend_page_with_parameters(self):
        """Test trend page with lab and test parameters"""
        with patch('app.db_manager.get_trend_data') as mock_trend:
            mock_trend.return_value = {
                "dates": ["2024-01-01", "2024-01-08"],
                "values": [0.1, 0.15],
                "lower_bounds": [0.05, 0.05],
                "upper_bounds": [0.15, 0.15]
            }
            
            response = client.get("/trend?lab=Lab1&test=BUPRENORPHINE")
            
            assert response.status_code == 200
            assert "Lab1" in response.text
            assert "BUPRENORPHINE" in response.text

    def test_heatmap_page_with_parameters(self):
        """Test heatmap page with test parameter"""
        with patch('app.db_manager.get_heatmap_data') as mock_heatmap:
            mock_heatmap.return_value = {
                "data": [{"x": 0, "y": 0, "v": 0.1}],
                "labs": ["Lab1"],
                "weeks": ["2024-01-01"]
            }
            
            response = client.get("/heatmap?test=BUPRENORPHINE")
            
            assert response.status_code == 200
            assert "BUPRENORPHINE" in response.text

@pytest.mark.asyncio
class TestAsyncAPI:
    """Test class for async API functionality"""
    
    async def test_database_operations(self):
        """Test database operations"""
        # This would require setting up a test database
        # For now, we'll test the structure
        assert hasattr(DatabaseManager, 'get_weekly_metrics')
        assert hasattr(DatabaseManager, 'get_flags')
        assert hasattr(DatabaseManager, 'get_expected_ranges')

if __name__ == "__main__":
    pytest.main([__file__])
