# Farelytics - AI-Powered Bus Fare Tracking & Prediction Agent

![Python](https://img.shields.io/badge/Python-3.12+-blue.svg)
![License](https://img.shields.io/badge/License-MIT-green.svg)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-CI-orange.svg)
![Cost](https://img.shields.io/badge/Cost-%E2%82%B90-brightgreen.svg)

An automated bus fare monitoring agent that tracks redBus prices, analyzes historical trends, and sends **BOOK NOW / WAIT / MONITOR** recommendations via email. Runs completely free on GitHub Actions + Supabase + Apify free tiers.

## Features

- **Automated Price Tracking**: Fetches real-time fares from redBus via Apify every 2 hours
- **Historical Analysis**: Stores every observation, calculates trends, volatility, and statistics
- **Smart Recommendations**: 
  - `BOOK NOW` - Prices rising, good time to book
  - `WAIT` - Prices dropping, wait for better deal
  - `MONITOR` - Insufficient data or stable prices
- **Email Alerts**: HTML + plain-text notifications for significant price changes
- **Zero Cost**: Runs entirely on free tiers (GitHub Actions, Supabase, Apify, Gmail)
- **Multi-Route**: Monitor unlimited routes simultaneously
- **Duplicate Prevention**: Unique constraints prevent duplicate observations/notifications

## Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│ GitHub      │────▶│ Apify       │────▶│ Supabase    │
│ Actions     │     │ (redBus)    │     │ PostgreSQL  │
│ (every 2hr) │     │ Actor       │     │ (5 tables)  │
└─────────────┘     └─────────────┘     └──────┬──────┘
                                               │
                                               ▼
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│ Gmail SMTP  │◀───│ Recommendation│◀───│ Analyzer    │
│ (Alerts)    │     │ Engine        │     │ (Stats/Trends)
└─────────────┘     └─────────────┘     └─────────────┘
```

## Quick Start

### 1. Prerequisites

| Service | Account Needed | Free Tier |
|---------|---------------|-----------|
| [GitHub](https://github.com) | Yes | 2,000 Actions min/mo |
| [Supabase](https://supabase.com) | Yes | 500MB DB, 1GB bandwidth |
| [Apify](https://apify.com) | Yes | ~100-500 events/mo |
| [Gmail](https://gmail.com) | Yes | Personal use |

### 2. Fork & Configure

```bash
# 1. Fork this repo on GitHub
# 2. Clone your fork
git clone https://github.com/YOUR_USERNAME/farelytics-agent
cd farelytics-agent

# 3. Add GitHub Secrets (Settings → Secrets → Actions)
# Required secrets:
# SUPABASE_URL, SUPABASE_ANON_KEY, APIFY_TOKEN
# SMTP_HOST, SMTP_PORT, SMTP_EMAIL, SMTP_PASSWORD
# ALERT_RECEIVER_EMAIL, MONTHLY_BUDGET_INR
```

### 3. Set Up Database

Run this SQL in your Supabase SQL Editor:

```sql
-- Copy contents of sql/schema.sql and run in Supabase Dashboard → SQL Editor
```

Or run via Python:

```bash
python -c "
import os
os.environ['SUPABASE_URL'] = 'https://your-project.supabase.co'
os.environ['SUPABASE_ANON_KEY'] = 'your-anon-key'
from supabase import create_client
# ... run schema creation
"
```

### 4. Add Your First Route

```bash
python add_route.py "Hyderabad" "Tirupati" "2026-12-25"
```

Or via Python:

```python
from supabase import create_client
supabase = create_client(os.getenv('SUPABASE_URL'), os.getenv('SUPABASE_ANON_KEY'))
supabase.table('monitored_routes').insert({
    'source': 'Hyderabad',
    'destination': 'Tirupati',
    'journey_date': '2026-12-25',
    'country': 'India',
    'is_active': True
}).execute()
```

### 5. Enable GitHub Actions

1. Go to your fork → **Actions** tab
2. Click **"I understand my workflows, go ahead and enable them"**
3. The workflow runs automatically every 2 hours (UTC)

## Project Structure

```
farelytics-agent/
├── app/
│   ├── main.py                    # Main orchestrator
│   ├── config.py                  # Configuration & constants
│   ├── scraper/
│   │   ├── apify_client.py        # Apify API integration
│   │   └── data_mapper.py         # JSON field normalization
│   ├── database/
│   │   └── supabase_client.py     # Repository pattern for 5 tables
│   ├── analyzer/
│   │   └── fare_analyzer.py       # Statistics, trends, volatility
│   ├── recommendation/
│   │   └── decision_engine.py     # BOOK NOW/WAIT/MONITOR logic
│   └── notifications/
│       ├── email_templates.py     # HTML + plain-text templates
│       └── email_service.py       # Gmail SMTP client
├── sql/
│   └── schema.sql                 # Supabase schema (5 tables)
├── .github/workflows/
│   └── fare_monitor.yml           # GitHub Actions workflow
├── requirements.txt               # Python dependencies
├── .env.example                   # Environment variables template
├── add_route.py                   # Helper script to add routes
└── README.md                      # This file
```

## Database Schema

| Table | Purpose | Key Features |
|-------|---------|--------------|
| `monitored_routes` | Routes to monitor | Unique: source+dest+date, active flag |
| `bus_services` | Individual bus services | FK→routes, unique: route+service_id |
| `fare_observations` | Historical prices | FK→services, unique: service+apify_run |
| `recommendations` | BOOK NOW/WAIT/MONITOR | FK→services, unique: service+fare |
| `notification_logs` | Email audit trail | FK→services, duplicate prevention |

## Configuration

Edit `config.py` or set environment variables:

```python
# Key settings
MAX_BUSES_PER_QUERY = 50          # Apify cost control
MONTHLY_BUDGET_INR = 0            # 0 = unlimited
SCHEDULE_CRON_UTC = "0 */2 * * *" # Every 2 hours
RECOMMENDATION_THRESHOLDS = {
    "fare_decrease_percentage": 10,
    "significant_increase_percentage": 20,
    "historical_min_observations": 3,
}
```

## Adding Routes

### Via Helper Script
```bash
python add_route.py "Delhi" "Jaipur" "2026-12-25"
python add_route.py "Mumbai" "Pune" "2026-12-30" --country India
```

### Via Python
```python
from supabase import create_client
supabase = create_client(SUPABASE_URL, SUPABASE_ANON_KEY)

supabase.table('monitored_routes').upsert({
    'source': 'Bangalore',
    'destination': 'Chennai',
    'journey_date': '2026-12-28',
    'country': 'India',
    'is_active': True
}, on_conflict='source,destination,journey_date,country').execute()
```

## Email Alerts

### Alert Types

| Type | Trigger | Subject Example |
|------|---------|-----------------|
| `fare_decrease` | Price drops >10% | "Bus Fare Alert – Hyderabad to Tirupati – Price Dropped" |
| `significant_increase` | Price rises >20% | "Bus Fare Alert – Hyderabad to Tirupati – Price Increased" |
| `book_now` | BOOK NOW rec + change | "Bus Fare Recommendation – BOOK NOW" |
| `wait` | WAIT recommendation | "Bus Fare Recommendation – WAIT" |

### Email Format

**HTML**: Styled with gradient header, fare details box, colored recommendation badge
**Plain-text**: Lightweight fallback with all key info

## Free Tier Limits & Cost Control

| Service | Limit | Monitoring |
|---------|-------|------------|
| GitHub Actions | 2,000 min/mo | ~720 runs/mo (2hr interval) |
| Supabase | 500MB DB, 1GB/mo bandwidth | Auto-cleanup old data |
| Apify | ~100-500 events/mo | `MONTHLY_BUDGET_INR` setting |
| Gmail SMTP | Personal use limits | Rate limiting (5min/route) |

### Budget Protection

```python
# In config.py or GitHub Secrets
MONTHLY_BUDGET_INR = 500  # Pauses scraping when exceeded
```

The agent will:
- ✅ Log budget warnings
- ✅ Skip Apify runs when budget exhausted
- ✅ Continue serving historical data
- ✅ Resume when budget resets (monthly)

## Local Development

```bash
# Install dependencies
pip install -r requirements.txt

# Set environment variables
cp .env.example .env
# Edit .env with your credentials

# Run single monitoring cycle
python app/main.py

# Run tests
pytest tests/ -v
```

## Testing

```bash
# Test core modules
python -c "from config import get_default_routes; print('Config OK')"

# Test database
python -c "
from supabase import create_client
s = create_client(URL, KEY)
print('Routes:', len(s.table('monitored_routes').select('*').execute().data))
"

# Test full cycle (with Apify token)
APIFY_TOKEN=your_token python -c "
import os
os.environ['APIFY_TOKEN'] = os.getenv('APIFY_TOKEN')
from app.main import run_fare_monitoring_cycle
print(run_fare_monitoring_cycle())
"
```

## Deploy to Production

1. **Push to GitHub** (triggers first run)
2. **Add all secrets** in GitHub repo settings
3. **Verify first run** in Actions tab
3. **Check Supabase** for stored observations
4. **Check email** for test alerts

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Apify 401 Unauthorized | Regenerate token at apify.com/user/settings |
| Supabase connection failed | Check URL and ANON_KEY in secrets |
| No data from Actor | Journey date may be past; use future date |
| Email not sending | Use Gmail App Password (not regular password) |
| GitHub Actions not running | Enable Actions in fork; check secrets |

## Cost Estimate (Monthly)

| Component | Free Tier Usage | Cost |
|-----------|----------------|------|
| GitHub Actions | ~720 runs × 30s = 360 min | $0 |
| Supabase | <100MB, <100MB bandwidth | $0 |
| Apify | ~100 runs × 50 buses = 5,000 events | $0 (free tier) |
| Gmail | <100 emails | $0 |
| **Total** | | **₹0** |

## Contributing

1. Fork the repo
2. Create feature branch (`git checkout -b feature/amazing-feature`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing-feature`)
5. Open Pull Request

## License

MIT License - see [LICENSE](LICENSE) for details.

## Disclaimer

This tool monitors publicly available bus fare data. It does not guarantee price predictions or booking outcomes. Use at your own discretion. Respect redBus Terms of Service and Apify usage limits.

---

**Built with**: Python 3.12+, Supabase, Apify, GitHub Actions, Gmail SMTP

**Author**: [Your Name](https://github.com/havish2001)

**Star this repo** if you find it useful! ⭐