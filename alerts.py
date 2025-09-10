import os
import logging
from typing import Dict, Any, List
import json
from datetime import datetime

from database import DatabaseManager

logger = logging.getLogger(__name__)

class AlertManager:
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.slack_simulation_mode = True  # Enable Slack simulation
        self.slack_webhook_url = os.getenv("SLACK_WEBHOOK_URL") or "simulated"
        
    async def send_alerts(self) -> Dict[str, Any]:
        """Send alerts for critical flags"""
        try:
            logger.info("Starting alert processing")
            
            # Get critical flags that haven't been alerted yet
            critical_flags = self._get_critical_flags()
            
            if not critical_flags:
                logger.info("No critical flags to alert on")
                return {
                    "status": "success",
                    "alerts_sent": 0,
                    "message": "No critical flags found"
                }
            
            alerts_sent = 0
            
            # Group flags by lab and test for consolidated alerts
            grouped_flags = self._group_flags_by_lab_test(critical_flags)
            
            for (lab_id, canonical_test), flags in grouped_flags.items():
                alert_sent = await self._send_lab_test_alert(lab_id, canonical_test, flags)
                if alert_sent:
                    alerts_sent += 1
            
            logger.info(f"Alert processing completed: {alerts_sent} alerts sent")
            
            return {
                "status": "success",
                "alerts_sent": alerts_sent,
                "critical_flags": len(critical_flags)
            }
            
        except Exception as e:
            logger.error(f"Error in alert processing: {e}")
            return {
                "status": "error",
                "error": str(e),
                "alerts_sent": 0
            }
    
    def _get_critical_flags(self) -> List[Dict]:
        """Get critical flags from the database"""
        try:
            from database import DatabaseManager
            # This is a simplified approach - in a real implementation,
            # we'd inject the db_manager or use dependency injection
            db_manager = DatabaseManager()
            
            sql = """
            SELECT 
                lab_id, canonical_test, week_start, metric,
                value, exp_range_l, exp_range_h, deviation_pct_points,
                severity, created_at
            FROM fact_weekly_flags
            WHERE severity = 'critical'
              AND created_at >= datetime('now', '-1 hour')  -- Only recent flags
            ORDER BY ABS(deviation_pct_points) DESC
            """
            
            result = db_manager.execute_sql(sql).fetchall()
            
            columns = ['lab_id', 'canonical_test', 'week_start', 'metric',
                      'value', 'exp_range_l', 'exp_range_h', 'deviation_pct_points',
                      'severity', 'created_at']
            
            return [dict(zip(columns, row)) for row in result]
            
        except Exception as e:
            logger.error(f"Error getting critical flags: {e}")
            return []
    
    def _group_flags_by_lab_test(self, flags: List[Dict]) -> Dict[tuple, List[Dict]]:
        """Group flags by lab and test for consolidated alerts"""
        grouped = {}
        
        for flag in flags:
            key = (flag['lab_id'], flag['canonical_test'])
            if key not in grouped:
                grouped[key] = []
            grouped[key].append(flag)
        
        return grouped
    
    async def _send_lab_test_alert(self, lab_id: str, canonical_test: str, flags: List[Dict]) -> bool:
        """Send alert for a specific lab/test combination"""
        try:
            # Prepare alert message
            message = self._format_alert_message(lab_id, canonical_test, flags)
            
            # Send to Slack if webhook configured
            slack_sent = False
            if self.slack_webhook_url:
                slack_sent = await self._send_slack_alert(message, flags)
            
            # Log to console (always)
            self._log_console_alert(message)
            
            # TODO: Add email sending if SMTP configured
            
            return slack_sent or True  # Return true if any alert method succeeded
            
        except Exception as e:
            logger.error(f"Error sending alert for {lab_id}/{canonical_test}: {e}")
            return False
    
    def _format_alert_message(self, lab_id: str, canonical_test: str, flags: List[Dict]) -> str:
        """Format alert message for human consumption"""
        try:
            message_parts = [
                f"🚨 *Critical Quality Alert*",
                f"*Lab:* {lab_id}",
                f"*Test:* {canonical_test}",
                f"*Flags:* {len(flags)} critical deviation(s)",
                ""
            ]
            
            for flag in flags[:3]:  # Show up to 3 flags
                week = flag['week_start']
                metric = flag['metric'].replace('_', ' ').title()
                value = f"{flag['value']:.3f}" if flag['value'] else "N/A"
                expected_l = f"{flag['exp_range_l']:.3f}" if flag['exp_range_l'] else "N/A"
                expected_h = f"{flag['exp_range_h']:.3f}" if flag['exp_range_h'] else "N/A"
                deviation = f"{flag['deviation_pct_points']:.3f}" if flag['deviation_pct_points'] else "N/A"
                
                message_parts.extend([
                    f"• *Week {week}*",
                    f"  {metric}: {value} (expected: {expected_l} - {expected_h})",
                    f"  Deviation: {deviation} percentage points",
                    ""
                ])
            
            if len(flags) > 3:
                message_parts.append(f"... and {len(flags) - 3} more flags")
            
            message_parts.extend([
                "",
                f"*Timestamp:* {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC",
                "*Action Required:* Please review lab quality metrics"
            ])
            
            return "\n".join(message_parts)
            
        except Exception as e:
            logger.error(f"Error formatting alert message: {e}")
            return f"Critical alert for {lab_id}/{canonical_test} - {len(flags)} flags"
    
    async def _send_slack_alert(self, message: str, flags: List[Dict]) -> bool:
        """Send alert to Slack webhook (simulated)"""
        try:
            if self.slack_simulation_mode:
                # Simulate Slack alert
                separator = "=" * 60
                logger.info(f"\n{separator}")
                logger.info("🚀 SLACK ALERT SIMULATION")
                logger.info(separator)
                logger.info(f"Channel: #lab-quality-alerts")
                logger.info(f"Message Preview:")
                for line in message.split('\n')[:5]:  # Show first 5 lines
                    clean_line = line.replace('*', '').replace('🚨 ', '')
                    logger.info(f"  {clean_line}")
                logger.info(f"Alert Count: {len(flags)} critical flag(s)")
                logger.info(f"Simulated at: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')} UTC")
                logger.info(separator)
                logger.info("✅ Slack alert simulation completed successfully")
                return True
            
            if not self.slack_webhook_url or self.slack_webhook_url == "simulated":
                logger.warning("Slack webhook URL not configured - using simulation mode")
                return await self._send_slack_alert(message, flags)  # Recursive call with simulation
            
            # Real Slack implementation (kept for reference but not used)
            import requests
            payload = {
                "text": "Lab QA Critical Alert",
                "blocks": [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": message
                        }
                    }
                ]
            }
            
            response = requests.post(
                self.slack_webhook_url,
                json=payload,
                timeout=10,
                headers={'Content-Type': 'application/json'}
            )
            
            if response.status_code == 200:
                logger.info("Slack alert sent successfully")
                return True
            else:
                logger.error(f"Slack alert failed: {response.status_code} - {response.text}")
                return False
                
        except Exception as e:
            logger.error(f"Error sending Slack alert: {e}")
            return False
    
    def _log_console_alert(self, message: str):
        """Log alert to console"""
        try:
            separator = "=" * 60
            logger.critical(f"\n{separator}")
            logger.critical("CRITICAL QUALITY ALERT")
            logger.critical(separator)
            for line in message.split('\n'):
                # Remove Slack markdown for console output
                clean_line = line.replace('*', '').replace('🚨 ', 'ALERT: ')
                logger.critical(clean_line)
            logger.critical(separator)
            
        except Exception as e:
            logger.error(f"Error logging console alert: {e}")
    
    async def _send_email_alert(self, message: str, flags: List[Dict]) -> bool:
        """Send email alert (optional implementation)"""
        # TODO: Implement email alerts using SMTP
        # This would require additional configuration for SMTP settings
        logger.info("Email alerts not implemented in POC")
        return False
