"""
Configuration module for the Farelytics Bus Fare Agent.

Provides configuration constants, default values, and quota management.
All sensitive values should be loaded from environment variables or GitHub Secrets.
"""

import os
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Any

# ===== APIFY CONFIGURATION =====
APIFY_API_BASE = "https://api.apify.com/v2"
# Use Actor ID from Apify (CTo6fbx8UwpCCPjgZ for rl1987/redbus-api-scraper)
DEFAULT_ACTOR = "CTo6fbx8UwpCCPjgZ"
MAX_BUSES_PER_QUERY = 50  # Configurable limit to control Apify costs
DEFAULT_MONTHLY_BUDGET_INR = 0  # 0 means unlimited (monitor via APIfy usage stats)

# ===== SUPABASE CONFIGURATION =====
SUPABASE_TABLES = {
    "monitored_routes": "monitored_routes",
    "bus_services": "bus_services",
    "fare_observations": "fare_observations",
    "recommendations": "recommendations",
    "notification_logs": "notification_logs",
}

# ===== GMAIL SMTP CONFIGURATION =====
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587  # STARTTLS
DEFAULT_SENDER_EMAIL = "fare.alerts@example.com"

# ===== SCHEDULING CONFIGURATION =====
SCHEDULE_CRON_UTC = "0 */2 * * *"  # Every 2 hours in UTC
INTERVAL_HOURS = 2
TIMEZONE_OFFSET_INDIA = 5.5  # IST = UTC + 5:30

# ===== RECOMMENDATION THRESHOLDS =====
RECOMMENDATION_THRESHOLDS = {
    "fare_decrease_percentage": 10,  # Alert on fare decrease > 10%
    "significant_increase_percentage": 20,  # Alert on significant increase > 20%
    "historical_min_observations": 3,  # Min observations for analysis
    "confidence_low": 30,
    "confidence_medium": 60,
    "confidence_high": 80,
}

# ===== EMAIL CONFIGURATION =====
EMAIL_TEMPLATES = {
    "subject_templates": {
        "fare_dropped": "Bus Fare Alert – {source} to {dest} – Price Dropped",
        "significant_increase": "Bus Fare Alert – {source} to {dest} – Price Increased",
        "book_now": "Bus Fare Recommendation – {source} to {dest} – BOOK NOW",
        "wait": "Bus Fare Recommendation – {source} to {dest} – WAIT",
        "monitor": "Bus Fare Update – {source} to {dest} – MONITOR",
    },
    "html_template": """<html>
<body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
    <div style="background: linear-gradient(135, #667eea 0%, #764ba2 100%); color: white; padding: 20px; border-radius: 8px 8px 0 0;">
        <h2 style="margin: 0;">Bus Fare Alert</h2>
    </div>
    <div style="border: 1px solid #e0e0e0; border-top: none; border-radius: 0 0 8px 8px; padding: 20px; background: #f9f9f9;">
        {content}
    </div>
</body>
</html>""",
    "plain_template": """Subject: Bus Fare Alert – {source} to {dest} – {change}

Route: {source} → {dest}
Journey date: {journey_date}
Operator: {operator}
Current fare: ₹{current_fare}
Previous fare: ₹{previous_fare}
Price change: {change_percent}%
Recommendation: {recommendation}

Reason: {reason}
""",
}

# ===== LOGGING CONFIGURATION =====
LOGGING = {
    "level": os.getenv("LOG_LEVEL", "INFO"),
    "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    "file": "logs/agent.log",
    "max_bytes": 10485760,  # 10MB
    "backup_count": 5,
}

# ===== DEFAULT MONITORED ROUTES (can be overridden via DB) =====
DEFAULT_ROUTES = [
    {
        "source": "Hyderabad",
        "destination": "Bangalore",
        "journey_date": "2026-12-25",
        "country": "India",
    },
    {
        "source": "Chennai",
        "destination": "Mumbai",
        "journey_date": "2026-12-30",
        "country": "India",
    },
]

# Ensure logs directory exists
LOGS_DIR = Path(__file__).parent.parent / "logs"
LOG_DIR_PATH = LOGS_DIR
LOG_DIR_PATH.mkdir(parents=True, exist_ok=True)

# ===== HELPER FUNCTIONS =====


def get_monthly_budget_inr() -> int:
    """Get configured monthly budget in INR. 0 means unlimited."""
    budget_str = os.getenv("MONTHLY_BUDGET_INR", str(DEFAULT_MONTHLY_BUDGET_INR))
    try:
        budget = int(budget_str)
        return budget if budget >= 0 else 0
    except ValueError:
        return DEFAULT_MONTHLY_BUDGET_INR


def is_budget_unlimited() -> bool:
    """Check if monthly budget is set to unlimited (0)."""
    return get_monthly_budget_inr() == 0


def get_schedule_cron() -> str:
    """Get the GitHub Actions cron schedule."""
    return os.getenv("SCHEDULE_CRON", SCHEDULE_CRON_UTC)


def get_interval_hours() -> int:
    """Get the scheduling interval in hours."""
    return int(os.getenv("SCHEDULE_INTERVAL_HOURS", str(INTERVAL_HOURS)))


def validate_route(route: dict) -> bool:
    """Validate a route configuration dictionary."""
    required_fields = {"source", "destination", "journey_date", "country"}
    return all(field in route for field in required_fields)


def get_default_routes() -> list:
    """Get default monitored routes."""
    return [r for r in DEFAULT_ROUTES if validate_route(r)]