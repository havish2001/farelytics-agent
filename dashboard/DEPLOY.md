# Deploying Farelytics Dashboard

## Option 1: Streamlit Cloud (Recommended - Free)

### 1. Push dashboard to GitHub
```bash
cd /c/users/DELL/Desktop/Farelyitcs-agent
git add dashboard/
git commit -m "feat: add Streamlit dashboard"
git push origin main
```

### 2. Deploy on Streamlit Cloud
1. Go to [share.streamlit.io](https://share.streamlit.io)
2. Sign in with GitHub
3. Click **"New app"**
4. Repository: `havish2001/farelytics-agent`
5. Branch: `main`
6. Main file path: `dashboard/streamlit_app.py`
7. Click **"Deploy!"**

### 3. Add Secrets in Streamlit Cloud
After deployment, go to your app settings → **Secrets** and add:

```toml
SUPABASE_URL = "https://wuldrfmqhwwsizuzzwgy.supabase.co"
SUPABASE_ANON_KEY = "sb_publishable_yXZXcmg997P_LAonvr8HCw_bAnZfr_0"
```

### 4. Your Dashboard is Live!
- URL: `https://your-app-name.streamlit.app`
- Auto-refreshes every 5 minutes
- Share the link with anyone!

---

## Option 2: Local Development

```bash
# 1. Install dependencies
cd dashboard
pip install -r requirements.txt

# 2. Set environment variables
export SUPABASE_URL="https://wuldrfmqhwwsizuzzwgy.supabase.co"
export SUPABASE_ANON_KEY="sb_publishable_yXZXcmg997P_LAonvr8HCw_bAnZfr_0"

# 3. Run locally
streamlit run streamlit_app.py
```

Open: http://localhost:8501

---

## Option 3: GitHub Pages (Static Dashboard)

For a lightweight static dashboard, create a GitHub Action that generates HTML:

```yaml
# .github/workflows/dashboard.yml
name: Generate Dashboard

on:
  schedule:
    - cron: '0 */2 * * *'  # Every 2 hours
  workflow_dispatch:

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: pip install pandas plotly supabase
      - run: python generate_dashboard.py
      - uses: peaceiris/actions-gh-pages@v3
        with:
          github_token: ${{ secrets.GITHUB_TOKEN }}
          publish_dir: ./dashboard_output
```

Then enable GitHub Pages in repo settings → Pages → Deploy from `gh-pages` branch.

---

## Dashboard Features

| Feature | Description |
|---------|-------------|
| 📊 **Route Overview** | All active routes with journey dates |
| 🚌 **Services Table** | All bus services with current fares, seats, ratings |
| 🎯 **Recommendations** | Color-coded BOOK NOW / WAIT / MONITOR cards |
| 📈 **Price Charts** | Interactive Plotly charts with trend lines |
| 📊 **Statistics** | Current, min, max, avg, price change % |
| 🔄 **Auto-refresh** | Every 5 minutes (configurable) |
| 🔍 **Raw Data** | Expandable tabs for raw data exploration |
| 📱 **Responsive** | Works on mobile and desktop |

---

## Customization

Edit `dashboard/streamlit_app.py` to:
- Change colors in `st.markdown` CSS
- Add new charts in the Price History section
- Modify refresh interval (`ttl=300` = 5 minutes)
- Add new metrics in the Overview section