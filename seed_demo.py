import logging
from datetime import datetime, timedelta
from typing import Dict, Any
import random
import pandas as pd

from database import DatabaseManager

logger = logging.getLogger(__name__)

class DemoDataGenerator:
    def __init__(self, db_manager: DatabaseManager, config: Dict[str, Any]):
        self.db_manager = db_manager
        self.config = config
        
    async def generate_demo_data(self) -> int:
        """Generate synthetic demo data for testing"""
        try:
            logger.info("Starting demo data generation")
            
            # Get demo configuration
            demo_config = self.config.get('demo_generator', {})
            num_labs = demo_config.get('labs', 5)
            tests = demo_config.get('tests', ['BUPRENORPHINE', 'RPR', 'PHAGO'])
            
            # Generate 18-24 months of data
            months_back = random.randint(18, 24)
            start_date = datetime.now() - timedelta(days=months_back * 30)
            end_date = datetime.now()
            
            # Clear existing staging data
            self.db_manager.execute_sql("DELETE FROM stg_results")
            
            records = []
            
            # Generate lab names
            lab_names = [f"Lab{i+1}" for i in range(num_labs)]
            
            current_date = start_date
            while current_date <= end_date:
                # Generate data for each lab and test combination
                for lab_name in lab_names:
                    for test in tests:
                        # Generate daily test results
                        daily_count = self._get_daily_test_count(test, current_date)
                        
                        for _ in range(daily_count):
                            record = self._generate_test_result(
                                lab_name, test, current_date
                            )
                            records.append(record)
                
                current_date += timedelta(days=1)
            
            # Create DataFrame and insert
            df = pd.DataFrame(records)
            rows_inserted = await self.db_manager.insert_staging_data(df)
            
            logger.info(f"Demo data generation completed: {rows_inserted} records generated")
            
            return rows_inserted
            
        except Exception as e:
            logger.error(f"Error generating demo data: {e}")
            raise
    
    def _get_daily_test_count(self, test: str, date: datetime) -> int:
        """Get realistic daily test count with some variability"""
        # Base counts vary by test type
        base_counts = {
            'BUPRENORPHINE': 15,
            'RPR': 25,
            'PHAGO': 20,
            'COCAINE': 18,
            'MORPHINE': 12
        }
        
        base_count = base_counts.get(test, 15)
        
        # Add weekly patterns (less testing on weekends)
        weekday = date.weekday()
        if weekday >= 5:  # Weekend
            base_count = int(base_count * 0.3)
        
        # Add random variation (+/- 50%)
        variation = random.uniform(0.5, 1.5)
        
        return max(1, int(base_count * variation))
    
    def _generate_test_result(self, lab_name: str, test: str, date: datetime) -> Dict[str, Any]:
        """Generate a single test result record"""
        # Generate realistic positivity rates with some variation
        base_positivity = self._get_base_positivity_rate(test)
        
        # Add seasonal/trend variations
        trend_factor = self._get_trend_factor(test, date)
        
        # Add random lab-specific variation
        lab_factor = self._get_lab_factor(lab_name, test)
        
        # Calculate final positivity rate
        final_positivity = max(0.01, min(0.95, base_positivity * trend_factor * lab_factor))
        
        # Determine result flag
        rand_value = random.random()
        if rand_value < final_positivity:
            result_flag = 'POS'
        elif rand_value < final_positivity + 0.05:  # 5% equivocal
            result_flag = 'EQUIV'
        elif rand_value < final_positivity + 0.08:  # 3% uninterpreted
            result_flag = 'UNINT'
        else:
            result_flag = 'NEG'
        
        # Generate other fields
        return {
            'lab_system_acn': f"{lab_name}_SYS",
            'lab_name_raw': lab_name,
            'order_code': f"ORD_{random.randint(1000, 9999)}",
            'result_name': test,
            'loinc_code': self._get_loinc_code(test),
            'result_value': self._get_result_value(result_flag),
            'result_flag': result_flag,
            'result_date': date.strftime('%Y-%m-%d')
        }
    
    def _get_base_positivity_rate(self, test: str) -> float:
        """Get realistic base positivity rates by test type"""
        rates = {
            'BUPRENORPHINE': 0.12,  # 12% baseline
            'RPR': 0.08,           # 8% baseline
            'PHAGO': 0.15,         # 15% baseline
            'COCAINE': 0.18,       # 18% baseline
            'MORPHINE': 0.10       # 10% baseline
        }
        
        return rates.get(test, 0.10)
    
    def _get_trend_factor(self, test: str, date: datetime) -> float:
        """Generate realistic trends over time"""
        # Create some seasonal patterns and long-term trends
        days_from_start = (date - datetime(2023, 1, 1)).days
        
        # Seasonal component (annual cycle)
        seasonal = 1 + 0.1 * math.sin(2 * math.pi * days_from_start / 365.25)
        
        # Long-term trend (slight increase over time for some tests)
        if test in ['BUPRENORPHINE', 'COCAINE']:
            trend = 1 + 0.0001 * days_from_start  # Slight upward trend
        else:
            trend = 1 - 0.00005 * days_from_start  # Slight downward trend
        
        # Random monthly variations
        monthly_variation = 1 + 0.1 * (random.random() - 0.5)
        
        return max(0.5, min(2.0, seasonal * trend * monthly_variation))
    
    def _get_lab_factor(self, lab_name: str, test: str) -> float:
        """Generate consistent lab-specific factors"""
        # Use hash for consistency
        seed = hash(f"{lab_name}_{test}") % 1000
        random.seed(seed)
        
        # Some labs have consistently higher/lower rates
        factor = random.uniform(0.7, 1.4)
        
        # Reset random seed
        random.seed()
        
        return factor
    
    def _get_loinc_code(self, test: str) -> str:
        """Get LOINC codes for tests"""
        loinc_codes = {
            'BUPRENORPHINE': '3397-7',
            'RPR': '20507-0',
            'PHAGO': '13954-3',
            'COCAINE': '3397-8',
            'MORPHINE': '3527-9'
        }
        
        return loinc_codes.get(test, '99999-9')
    
    def _get_result_value(self, result_flag: str) -> str:
        """Generate appropriate result values"""
        if result_flag == 'POS':
            return 'POSITIVE'
        elif result_flag == 'NEG':
            return 'NEGATIVE'
        elif result_flag == 'EQUIV':
            return 'EQUIVOCAL'
        else:
            return 'UNINTERPRETED'

# Import math for trend calculations
import math
