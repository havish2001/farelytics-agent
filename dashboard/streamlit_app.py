#!/usr/bin/env python3
"""
Farelytics Streamlit Dashboard - redBus-like Landing Page Flow
Deploy free on: https://streamlit.io/cloud
"""

import os
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta, date
from supabase import create_client

# Import our Apify sync module
try:
    from dashboard.apify_sync import fetch_fares_realtime, fetch_and_store_fares
    APIFY_AVAILABLE = True
except ImportError:
    APIFY_AVAILABLE = False
    def fetch_fares_realtime(*args, **kwargs):
        return {"success": False, "services": [], "observations": [], "message": "Apify sync not available", "raw_items": []}
    def fetch_and_store_fares(*args, **kwargs):
        return {"success": False, "message": "Apify sync not available"}

# Page config
st.set_page_config(
    page_title="Farelytics - Smart Bus Fare Predictions",
    page_icon="🚌",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Custom CSS
st.markdown("""
<style>
    /* Hide default Streamlit elements */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}

    /* Landing page styles */
    .landing-container {
        max-width: 800px;
        margin: 0 auto;
        padding: 2rem 1rem;
    }
    .landing-title {
        font-size: 3rem;
        font-weight: 800;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        text-align: center;
        margin-bottom: 0.5rem;
    }
    .landing-subtitle {
        text-align: center;
        color: #666;
        font-size: 1.2rem;
        margin-bottom: 2rem;
    }
    .search-card {
        background: white;
        border-radius: 16px;
        padding: 2rem;
        box-shadow: 0 4px 24px rgba(0,0,0,0.1);
        border: 1px solid #f0f0f0;
    }
    .search-input {
        font-size: 1.1rem;
        padding: 0.75rem 1rem;
        border: 2px solid #e0e0e0;
        border-radius: 8px;
        width: 100%;
        transition: border-color 0.2s;
    }
    .search-input:focus {
        border-color: #667eea;
        outline: none;
    }
    .search-btn {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        font-size: 1.2rem;
        font-weight: 600;
        padding: 1rem 2rem;
        border: none;
        border-radius: 8px;
        cursor: pointer;
        width: 100%;
        transition: transform 0.1s;
    }
    .search-btn:hover {
        transform: translateY(-2px);
    }

    /* Results page styles */
    .bus-card {
        background: white;
        border-radius: 12px;
        padding: 1.25rem;
        margin: 0.75rem 0;
        box-shadow: 0 2px 8px rgba(0,0,0,0.08);
        border: 1px solid #f0f0f0;
        transition: box-shadow 0.2s, transform 0.1s;
    }
    .bus-card:hover {
        box-shadow: 0 4px 16px rgba(0,0,0,0.12);
        transform: translateY(-2px);
    }
    .recommendation-badge {
        display: inline-flex;
        align-items: center;
        gap: 0.5rem;
        padding: 0.4rem 0.8rem;
        border-radius: 20px;
        font-weight: 600;
        font-size: 0.85rem;
    }
    .badge-book { background: #d4edda; color: #155724; }
    .badge-wait { background: #fff3cd; color: #856404; }
    .badge-monitor { background: #cfe2f3; color: #004085; }
    .confidence-bar {
        height: 6px;
        border-radius: 3px;
        background: #e0e0e0;
        overflow: hidden;
    }
    .confidence-fill {
        height: 100%;
        border-radius: 3px;
        transition: width 0.5s ease;
    }
    .fill-high { background: #00cc44; }
    .fill-medium { background: #ffaa00; }
    .fill-low { background: #ff4b4b; }

    .results-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 1rem;
        padding-bottom: 1rem;
        border-bottom: 1px solid #f0f0f0;
    }
    .filter-section {
        display: flex;
        gap: 1rem;
        margin-bottom: 1.5rem;
        flex-wrap: wrap;
    }
    .filter-select {
        padding: 0.5rem 1rem;
        border: 1px solid #e0e0e0;
        border-radius: 8px;
        background: white;
    }

    .bus-row {
        display: grid;
        grid-template-columns: 2.5fr 1fr 1fr 1fr 1.5fr;
        gap: 1rem;
        align-items: center;
        padding: 1rem;
        background: white;
        border-radius: 10px;
        margin: 0.5rem 0;
        box-shadow: 0 2px 8px rgba(0,0,0,0.06);
        border: 1px solid #f0f0f0;
    }
    .bus-info h4 { margin: 0; font-size: 1.1rem; }
    .bus-info p { margin: 0.25rem 0; color: #666; font-size: 0.9rem; }
    .fare-display { font-size: 1.5rem; font-weight: 700; color: #333; }
    .seats-display { color: #666; }
    .btn-primary {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        border: none;
        padding: 0.6rem 1.2rem;
        border-radius: 8px;
        font-weight: 600;
        cursor: pointer;
    }
    .btn-secondary {
        background: white;
        color: #667eea;
        border: 2px solid #667eea;
        padding: 0.6rem 1.2rem;
        border-radius: 8px;
        font-weight: 600;
        cursor: pointer;
    }
    .btn-alert {
        background: #fff3cd;
        color: #856404;
        border: none;
        padding: 0.6rem 1.2rem;
        border-radius: 8px;
        font-weight: 600;
        cursor: pointer;
    }

    /* Detail page */
    .detail-header {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        margin-bottom: 1.5rem;
        padding-bottom: 1rem;
        border-bottom: 1px solid #f0f0f0;
    }
    .back-btn {
        background: white;
        color: #667eea;
        border: 2px solid #667eea;
        padding: 0.5rem 1rem;
        border-radius: 8px;
        font-weight: 600;
        cursor: pointer;
    }
    .stat-card {
        background: white;
        border-radius: 12px;
        padding: 1.25rem;
        box-shadow: 0 2px 8px rgba(0,0,0,0.06);
        border: 1px solid #f0f0f0;
        text-align: center;
    }
    .stat-value { font-size: 2rem; font-weight: 700; color: #333; }
    .stat-label { color: #666; font-size: 0.9rem; margin-top: 0.25rem; }

    /* Sidebar */
    .sidebar-content { padding: 1rem; }

    /* Animations */
    @keyframes fadeIn { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }
    .animate-in { animation: fadeIn 0.4s ease-out; }

    /* Mobile responsive */
    @media (max-width: 768px) {
        .bus-row { grid-template-columns: 1fr; gap: 0.5rem; }
    }
</style>
""", unsafe_allow_html=True)

# ===== CONFIGURATION =====
@st.cache_resource
def get_supabase():
    """Create Supabase client."""
    url = os.getenv("SUPABASE_URL") or st.secrets.get("SUPABASE_URL")
    key = os.getenv("SUPABASE_ANON_KEY") or st.secrets.get("SUPABASE_ANON_KEY")

    if not url or not key:
        st.error("⚠️ Supabase credentials not configured. Set SUPABASE_URL and SUPABASE_ANON_KEY in Streamlit secrets.")
        st.stop()

    return create_client(url, key)

supabase = get_supabase()

# ===== DATA FETCHING =====
@st.cache_data(ttl=300)  # Cache for 5 minutes
def fetch_all_routes():
    """Fetch all active monitored routes."""
    response = supabase.table('monitored_routes').select('*').eq('is_active', True).order('journey_date').execute()
    return pd.DataFrame(response.data) if response.data else pd.DataFrame()

@st.cache_data(ttl=300)
def fetch_services(route_id):
    """Fetch bus services for a route."""
    response = supabase.table('bus_services').select('*').eq('route_id', route_id).order('departure_time').execute()
    return pd.DataFrame(response.data) if response.data else pd.DataFrame()

@st.cache_data(ttl=300)
def fetch_observations(service_ids):
    """Fetch fare observations for given service IDs."""
    if not service_ids:
        return pd.DataFrame()

    response = supabase.table('fare_observations').select('*').in_('bus_service_id', service_ids).order('observed_at', desc=True).execute()
    df = pd.DataFrame(response.data) if response.data else pd.DataFrame()

    if not df.empty:
        # Handle various datetime formats from Supabase
        df['observed_at'] = pd.to_datetime(df['observed_at'], utc=True, errors='coerce')
        df['fare'] = pd.to_numeric(df['fare'], errors='coerce')

    return df

@st.cache_data(ttl=300)
def fetch_recommendations(service_ids):
    """Fetch latest recommendations."""
    if not service_ids:
        return pd.DataFrame()

    response = supabase.table('recommendations').select('*').in_('bus_service_id', service_ids).order('created_at', desc=True).execute()
    return pd.DataFrame(response.data) if response.data else pd.DataFrame()

@st.cache_data(ttl=300)
def fetch_alerts(user_email):
    """Fetch user alerts."""
    if not user_email:
        return pd.DataFrame()

    response = supabase.table('alerts').select('*').eq('user_email', user_email).eq('is_active', True).order('created_at', desc=True).execute()
    return pd.DataFrame(response.data) if response.data else pd.DataFrame()

# ===== DATABASE OPERATIONS =====
def add_route(source, destination, journey_date, country="India"):
    """Add a new monitored route."""
    try:
        result = supabase.table('monitored_routes').upsert({
            'source': source.strip(),
            'destination': destination.strip(),
            'journey_date': journey_date,
            'country': country,
            'is_active': True
        }, on_conflict='source,destination,journey_date,country').execute()
        return True, result.data
    except Exception as e:
        return False, str(e)

def add_alert(user_email, route_id, service_id, target_price, alert_type="price_below"):
    """Add a price alert for a specific bus service."""
    try:
        result = supabase.table('alerts').insert({
            'user_email': user_email,
            'route_id': route_id,
            'service_id': service_id,
            'target_price': target_price,
            'alert_type': alert_type,  # 'price_drop', 'price_below', 'seat_available'
            'is_active': True
        }).execute()
        return True, result.data
    except Exception as e:
        return False, str(e)

def deactivate_alert(alert_id):
    """Deactivate an alert."""
    try:
        result = supabase.table('alerts').update({'is_active': False}).eq('id', alert_id).execute()
        return True, result.data
    except Exception as e:
        return False, str(e)

# ===== HELPER FUNCTIONS =====
def calculate_stats(df):
    """Calculate fare statistics."""
    if df.empty:
        return {}

    fares = df['fare'].dropna()
    if fares.empty:
        return {}

    return {
        'count': len(fares),
        'current': fares.iloc[0] if len(fares) > 0 else 0,
        'previous': fares.iloc[1] if len(fares) > 1 else 0,
        'min': fares.min(),
        'max': fares.max(),
        'mean': fares.mean(),
        'median': fares.median(),
        'std': fares.std(),
    }

def format_price_change(current, previous):
    """Format price change with color."""
    if previous == 0:
        return "—", "gray"

    pct = ((current - previous) / previous) * 100
    if pct > 0:
        return f"+{pct:.1f}% 📈", "red"
    elif pct < 0:
        return f"{pct:.1f}% 📉", "green"
    return "0% ➡️", "gray"

def get_badge_class(rec):
    return {'BOOK NOW': 'badge-book', 'WAIT': 'badge-wait', 'MONITOR': 'badge-monitor'}.get(rec, 'badge-monitor')

def get_badge_icon(rec):
    return {'BOOK NOW': '✅', 'WAIT': '⏳', 'MONITOR': '📊'}.get(rec, '📊')

def get_confidence_class(conf):
    if conf >= 70: return 'fill-high'
    elif conf >= 50: return 'fill-medium'
    return 'fill-low'

# ===== SESSION STATE INIT =====
def init_session_state():
    """Initialize session state variables."""
    defaults = {
        'page': 'landing',  # landing, results, detail
        'search_source': '',
        'search_dest': '',
        'search_date': date.today() + timedelta(days=1),
        'selected_route_id': None,
        'selected_service_id': None,
        'user_email': '',
        'search_submitted': False,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val

# ===== PAGE COMPONENTS =====
def render_landing_page():
    """Landing page - redBus style search"""
    st.markdown("""
    <div class="landing-container animate-in">
        <h1 class="landing-title">🚌 Farelytics</h1>
        <p class="landing-subtitle">Smart bus fare predictions — Know when to book, when to wait</p>
    </div>
    """, unsafe_allow_html=True)

    st.markdown('<div class="search-card animate-in">', unsafe_allow_html=True)

    with st.form("search_form"):
        col1, col2, col3 = st.columns([2.5, 2.5, 1.5])
        with col1:
            source = st.text_input("📍 From", placeholder="e.g., Hyderabad", key="landing_source")
        with col2:
            dest = st.text_input("📍 To", placeholder="e.g., Tirupati", key="landing_dest")
        with col3:
            journey_date = st.date_input("📅 Date", min_value=date.today(), value=date.today() + timedelta(days=1))

        submitted = st.form_submit_button("🔍 Search Buses", use_container_width=True, type="primary")

        if submitted:
            if not source or not dest:
                st.error("Please enter both source and destination")
            else:
                st.session_state.search_source = source.strip()
                st.session_state.search_dest = dest.strip()
                st.session_state.search_date = journey_date.strftime('%Y-%m-%d')
                st.session_state.page = 'results'
                st.session_state.search_submitted = True
                st.rerun()

    st.markdown('</div>', unsafe_allow_html=True)

    # Features row
    st.markdown("<br>", unsafe_allow_html=True)
    col1, col2, col3 = st.columns(3)
    with col1:
        st.markdown("""
        <div style='text-align:center;padding:1.5rem;background:#f8f9fa;border-radius:12px;'>
            <h3>🎯 Smart Predictions</h3>
            <p style='color:#666'>BOOK NOW / WAIT / MONITOR with confidence scores</p>
        </div>
        """, unsafe_allow_html=True)
    with col2:
        st.markdown("""
        <div style='text-align:center;padding:1.5rem;background:#f8f9fa;border-radius:12px;'>
            <h3>📈 Price History</h3>
            <p style='color:#666'>Track fare trends & volatility for every bus</p>
        </div>
        """, unsafe_allow_html=True)
    with col3:
        st.markdown("""
        <div style='text-align:center;padding:1.5rem;background:#f8f9fa;border-radius:12px;'>
            <h3>🔔 Price Alerts</h3>
            <p style='color:#666'>Get notified when fares drop below your target</p>
        </div>
        """, unsafe_allow_html=True)

def render_results_page():
    """Search results page with bus list and predictions"""
    source = st.session_state.search_source
    dest = st.session_state.search_dest
    journey_date = st.session_state.search_date

    # Header with back button
    col1, col2 = st.columns([1, 6])
    with col1:
        if st.button("← Back", key="back_to_landing"):
            st.session_state.page = 'landing'
            st.rerun()
    with col2:
        st.markdown(f"""
        <div style='margin-top:0.5rem;'>
            <h2 style='margin:0'>{source} → {dest}</h2>
            <p style='margin:0;color:#666'>{journey_date}</p>
        </div>
        """, unsafe_allow_html=True)

    # Check if route exists in monitored routes
    routes_df = fetch_all_routes()
    matching = routes_df[
        (routes_df['source'].str.lower() == source.lower()) &
        (routes_df['destination'].str.lower() == dest.lower()) &
        (routes_df['journey_date'] == journey_date)
    ]

    if matching.empty:
        st.warning(f"Route {source} → {dest} on {journey_date} is not being monitored yet.")
        if st.button("➕ Add to Monitoring & Search", type="primary"):
            success, _ = add_route(source, dest, journey_date)
            if success:
                st.success("Route added! Fetching buses...")
                st.cache_data.clear()
                st.rerun()
            else:
                st.error("Failed to add route")
        return

    route_id = matching.iloc[0]['id']
    st.session_state.selected_route_id = route_id

    # ===== REAL-TIME FETCH SECTION =====
    st.markdown("---")
    col_fetch1, col_fetch2 = st.columns([3, 1])
    with col_fetch1:
        st.info("🚌 Showing cached data. Click 'Fetch Live' to get real-time fares from redBus via Apify.")
    with col_fetch2:
        if st.button("🔄 Fetch Live Data from redBus", type="primary", use_container_width=True):
            with st.spinner("Fetching real-time fares from redBus via Apify... (takes ~30-60 seconds)"):
                with st.status("Fetching live data...", expanded=True) as status:
                    st.write("🔄 Triggering Apify Actor...")
                    result = fetch_and_store_fares(source, destination, journey_date)

                    if result["success"]:
                        status.update(label="✅ Fetch complete!", state="complete")
                        st.success(f"✅ {result.get('message', 'Data fetched and stored')}")
                        if result.get("raw_items"):
                            st.info(f"📦 Raw items from Apify: {len(result.get('raw_items', []))}")
                        if result.get("parsed_records"):
                            st.info(f"📋 Parsed records: {len(result.get('parsed_records', []))}")
                        st.cache_data.clear()
                        st.rerun()
                    else:
                        status.update(label="❌ Fetch failed", state="error")
                        st.error(f"❌ Fetch failed: {result.get('message', 'Unknown error')}")
                        if result.get("raw_items") is not None:
                            st.info(f"Raw items returned: {len(result.get('raw_items', []))}")

    st.markdown("---")

    # ===== DEBUG: Show what's in database =====
    with st.expander("🔧 Debug: Database State"):
        # Check services in DB for this route
        debug_services = fetch_services(route_id)
        st.write(f"Route ID: {route_id}")
        st.write(f"Services in DB: {len(debug_services)}")
        if not debug_services.empty:
            st.dataframe(debug_services[['id', 'operator_name', 'service_identifier', 'bus_type', 'departure_time']], hide_index=True)
        else:
            st.warning("No services found in database for this route")

        # Check observations
        if not debug_services.empty:
            service_ids = debug_services['id'].tolist()
            debug_obs = fetch_observations(service_ids)
            st.write(f"Observations: {len(debug_obs)}")
            if not debug_obs.empty:
                st.dataframe(debug_obs[['bus_service_id', 'fare', 'available_seats', 'observed_at']].head(10), hide_index=True)

    # ===== FILTERS & SORT =====
    st.markdown("### 🔍 Filters & Sort")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        price_filter = st.selectbox("Price Range", ["All", "Under ₹800", "₹800-1200", "₹1200-1600", "Above ₹1600"])
    with col2:
        bus_type_filter = st.selectbox("Bus Type", ["All", "AC Sleeper", "AC Seater", "Non-AC Sleeper", "Non-AC Seater"])
    with col3:
        sort_by = st.selectbox("Sort By", ["Departure Time", "Price (Low to High)", "Price (High to Low)", "Recommendation"])
    with col4:
        show_rec = st.selectbox("Recommendation", ["All", "🟢 BOOK NOW", "🟡 WAIT", "🔵 MONITOR"])

    # ===== MERGE DATA =====
    # Get latest observations
    if not obs_df.empty:
        latest_obs = obs_df.sort_values('observed_at').groupby('bus_service_id').last().reset_index()
        display_df = services_df.merge(
            latest_obs[['bus_service_id', 'fare', 'available_seats', 'observed_at', 'rating']],
            left_on='id', right_on='bus_service_id', how='left'
        )
    else:
        display_df = services_df.copy()
        display_df['fare'] = None
        display_df['available_seats'] = None
        display_df['observed_at'] = None
        display_df['rating'] = None

    # Add recommendations
    if not rec_df.empty:
        latest_rec = rec_df.sort_values('created_at').groupby('bus_service_id').last().reset_index()
        display_df = display_df.merge(
            latest_rec[['bus_service_id', 'recommendation', 'confidence', 'reason']],
            left_on='id', right_on='bus_service_id', how='left'
        )
    else:
        display_df['recommendation'] = None
        display_df['confidence'] = None
        display_df['reason'] = None

    # Apply filters
    filtered_df = display_df.copy()

    if price_filter != "All":
        if price_filter == "Under ₹800":
            filtered_df = filtered_df[filtered_df['fare'] < 800] if 'fare' in filtered_df else filtered_df
        elif price_filter == "₹800-1200":
            filtered_df = filtered_df[(filtered_df['fare'] >= 800) & (filtered_df['fare'] <= 1200)] if 'fare' in filtered_df else filtered_df
        elif price_filter == "₹1200-1600":
            filtered_df = filtered_df[(filtered_df['fare'] >= 1200) & (filtered_df['fare'] <= 1600)] if 'fare' in filtered_df else filtered_df
        elif price_filter == "Above ₹1600":
            filtered_df = filtered_df[filtered_df['fare'] > 1600] if 'fare' in filtered_df else filtered_df

    if bus_type_filter != "All":
        filtered_df = filtered_df[filtered_df['bus_type'] == bus_type_filter]

    if show_rec != "All":
        rec_map = {"🟢 BOOK NOW": "BOOK NOW", "🟡 WAIT": "WAIT", "🔵 MONITOR": "MONITOR"}
        filtered_df = filtered_df[filtered_df['recommendation'] == rec_map[show_rec]]

    # Sort
    if sort_by == "Price (Low to High)":
        filtered_df = filtered_df.sort_values('fare', na_position='last')
    elif sort_by == "Price (High to Low)":
        filtered_df = filtered_df.sort_values('fare', na_position='first', ascending=False)
    elif sort_by == "Recommendation":
        rec_order = {'BOOK NOW': 0, 'WAIT': 1, 'MONITOR': 2}
        filtered_df['rec_order'] = filtered_df['recommendation'].map(rec_order).fillna(3)
        filtered_df = filtered_df.sort_values('rec_order')
    else:
        filtered_df = filtered_df.sort_values('departure_time')

    # ===== RESULTS HEADER =====
    st.markdown(f"""
    <div class='results-header animate-in'>
        <h3 style='margin:0'>{len(filtered_df)} buses found</h3>
        <span style='color:#667eea;font-weight:600'>{source} → {dest} • {journey_date}</span>
    </div>
    """, unsafe_allow_html=True)

    # ===== BUS CARDS =====
    if filtered_df.empty:
        st.info("No buses match your filters. Try adjusting your criteria.")
        return

    for _, bus in filtered_df.iterrows():
        rec = bus.get('recommendation', 'MONITOR')
        conf = bus.get('confidence', 0)
        # Ensure conf is numeric
        try:
            conf = float(conf) if conf is not None else 0
        except (ValueError, TypeError):
            conf = 0
        fare = bus.get('fare')
        seats = bus.get('available_seats')
        rating = bus.get('rating')

        badge_class = {'BOOK NOW': 'badge-book', 'WAIT': 'badge-wait', 'MONITOR': 'badge-monitor'}.get(rec, 'badge-monitor')
        badge_icon = {'BOOK NOW': '✅', 'WAIT': '⏳', 'MONITOR': '📊'}.get(rec, '📊')
        conf_class = 'fill-high' if conf >= 70 else 'fill-medium' if conf >= 50 else 'fill-low'

        st.markdown(f"""
        <div class='bus-row animate-in'>
            <div class='bus-info'>
                <h4>{bus['operator_name']} <span style='font-weight:400;font-size:0.9rem;color:#666'>({bus['service_identifier']})</span></h4>
                <p>{bus['bus_type']} • Dep: {bus['departure_time']} → Arr: {bus['arrival_time']}</p>
            </div>
            <div style='text-align:center'>
                <div class='fare-display'>₹{int(fare) if pd.notna(fare) else '—'}</div>
                <small style='color:#667eea'>per seat</small>
            </div>
            <div style='text-align:center'>
                <div class='seats-display'>{'💺 ' + str(int(seats)) + ' seats' if pd.notna(seats) else '—'}</div>
                <small>{'⭐ ' + str(rating) if pd.notna(rating) else ''}</small>
            </div>
            <div style='text-align:center'>
                <span class='recommendation-badge {badge_class}'>
                    {badge_icon} {rec}
                </span>
                <div class='confidence-bar' style='margin-top:4px'>
                    <div class='confidence-fill {conf_class}' style='width:{conf}%'></div>
                </div>
                <small style='color:#666'>{int(conf)}% confident</small>
            </div>
            <div style='text-align:center;display:flex;flex-direction:column;gap:0.5rem'>
        """, unsafe_allow_html=True)

        # Action buttons using Streamlit buttons
        col1, col2, col3 = st.columns([1,1,1])
        with col1:
            if st.button("📊 View History", key=f"hist_{bus['id']}", use_container_width=True):
                st.session_state.selected_service_id = bus['id']
                st.session_state.page = 'detail'
                st.rerun()
        with col2:
            target = st.number_input("Target ₹", min_value=100, max_value=10000,
                                    value=int(fare)-100 if pd.notna(fare) else 1000,
                                    step=50, key=f"target_{bus['id']}", label_visibility="collapsed")
            if st.button("🔔 Alert", key=f"alert_btn_{bus['id']}", use_container_width=True):
                email = st.session_state.get('user_email', '')
                if email:
                    success, _ = add_alert(st.session_state.user_email, st.session_state.selected_route_id, bus['id'], target)
                    if success: st.success(f"Alert set @ ₹{target}!")
                    else: st.error("Failed to set alert")
                else:
                    st.warning("Enter email in sidebar")
        with col3:
            if st.button("📋 Compare", key=f"compare_{bus['id']}", use_container_width=True):
                st.info("Comparison feature coming soon!")

        st.markdown("</div></div>", unsafe_allow_html=True)

def render_detail_page():
    """Bus detail page with full history and prediction"""
    service_id = st.session_state.selected_service_id

    # Fetch service info
    try:
        service_resp = supabase.table('bus_services').select('*').eq('id', service_id).execute()
        if not service_resp.data:
            st.error("Service not found")
            st.session_state.page = 'results'
            st.rerun()
            return
        bus = service_resp.data[0]
    except:
        st.error("Service not found")
        st.session_state.page = 'results'
        st.rerun()
        return

    route_id = bus['route_id']
    try:
        route_resp = supabase.table('monitored_routes').select('*').eq('id', route_id).execute()
        route = route_resp.data[0] if route_resp.data else {}
    except:
        route = {}

    # Header
    col1, col2 = st.columns([1, 6])
    with col1:
        if st.button("← Back to Results", key="back_to_results"):
            st.session_state.page = 'results'
            st.rerun()
    with col2:
        st.markdown(f"""
        <div class='detail-header'>
            <div>
                <h2 style='margin:0'>{bus['operator_name']} ({bus['service_identifier']})</h2>
                <p style='margin:0.25rem 0;color:#666'>{bus['bus_type']} • {bus['departure_time']} → {bus['arrival_time']}</p>
                <p style='margin:0;color:#666'>{route.get('source','')} → {route.get('destination','')} • {route.get('journey_date','')}</p>
            </div>
        </div>
        """, unsafe_allow_html=True)

    # Fetch observations
    obs_df = fetch_observations([service_id])
    rec_df = fetch_recommendations([service_id])

    # Latest recommendation
    latest_rec = None
    if not rec_df.empty:
        latest_rec = rec_df.sort_values('created_at').iloc[0]

    # ===== TOP STATS =====
    stats = calculate_stats(obs_df) if not obs_df.empty else {}
    latest_rec_obj = latest_rec

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.markdown(f"""
        <div class='stat-card animate-in'>
            <div class='stat-value'>{'₹'+str(int(stats['current'])) if stats else '—'}</div>
            <div class='stat-label'>Current Fare</div>
        </div>
        """, unsafe_allow_html=True)
    with col2:
        change_text, change_color = format_price_change(stats.get('current',0), stats.get('previous',0)) if stats else ("—", "gray")
        st.markdown(f"""
        <div class='stat-card animate-in'>
            <div class='stat-value' style='color:{change_color}'>{change_text}</div>
            <div class='stat-label'>vs Previous</div>
        </div>
        """, unsafe_allow_html=True)
    with col3:
        rec = latest_rec_obj['recommendation'] if latest_rec_obj is not None else 'MONITOR'
        conf = latest_rec_obj.get('confidence', 0) if latest_rec_obj is not None else 0
        badge_class = {'BOOK NOW': 'badge-book', 'WAIT': 'badge-wait', 'MONITOR': 'badge-monitor'}.get(rec, 'badge-monitor')
        st.markdown(f"""
        <div class='stat-card animate-in'>
            <div class='stat-value' style='font-size:1.3rem'>
                <span class='recommendation-badge {badge_class}'>{get_badge_icon(rec)} {rec}</span>
            </div>
            <div class='stat-label'>{conf}% confident</div>
        </div>
        """, unsafe_allow_html=True)
    with col4:
        st.markdown(f"""
        <div class='stat-card animate-in'>
            <div class='stat-value'>{stats.get('count',0)}</div>
            <div class='stat-label'>Data Points</div>
        </div>
        """, unsafe_allow_html=True)

    # ===== RECOMMENDATION DETAIL =====
    if latest_rec_obj is not None:
        rec = latest_rec_obj['recommendation']
        reason = latest_rec_obj.get('reason', 'No reason provided')
        conf = latest_rec_obj.get('confidence', 0)
        badge_class = {'BOOK NOW': 'badge-book', 'WAIT': 'badge-wait', 'MONITOR': 'badge-monitor'}.get(rec, 'badge-monitor')

        st.markdown(f"""
        <div class='{'success-card' if rec=='BOOK NOW' else 'wait-card' if rec=='WAIT' else 'alert-card'} animate-in' style='margin:1.5rem 0'>
            <h3 style='margin:0 0 0.5rem 0'>{get_badge_icon(rec)} {rec} — {conf}% Confidence</h3>
            <p style='margin:0'>{reason}</p>
        </div>
        """, unsafe_allow_html=True)

    # ===== PRICE CHART =====
    st.markdown("## 📈 Price History")
    if not obs_df.empty and len(obs_df) > 1:
        service_obs = obs_df.sort_values('observed_at')

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=service_obs['observed_at'], y=service_obs['fare'],
            mode='lines+markers', name='Fare (₹)',
            line=dict(color='#667eea', width=3), marker=dict(size=10),
            hovertemplate='₹%{y:,.0f}<br>%{x|%b %d, %H:%M}<extra></extra>'
        ))

        if len(service_obs) >= 3:
            z = pd.Series(service_obs['fare'].values).rolling(2).mean()
            fig.add_trace(go.Scatter(
                x=service_obs['observed_at'], y=z, mode='lines',
                name='Trend (MA2)', line=dict(color='#ff6b6b', width=2, dash='dash')
            ))

        fig.update_layout(
            height=400, template="plotly_white", hovermode='x unified',
            xaxis_title="Date", yaxis_title="Fare (₹)",
            margin=dict(l=0, r=0, t=30, b=0)
        )
        st.plotly_chart(fig, use_container_width=True)

        # Stats row
        if stats:
            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("Current", f"₹{stats['current']:.0f}")
            c2.metric("Min", f"₹{stats['min']:.0f}")
            c3.metric("Max", f"₹{stats['max']:.0f}")
            c4.metric("Avg", f"₹{stats['mean']:.0f}")
            c5.metric("Volatility", f"{stats['std']:.0f}" if stats['std'] else "—")
    else:
        st.info("Need at least 2 price observations to show chart. Data updates every 2 hours.")

    # ===== PRICE ALERT =====
    st.markdown("## 🔔 Set Price Alert")
    user_email = st.session_state.get('user_email', '')
    if not user_email:
        st.warning("Enter your email in the sidebar to set price alerts")
    else:
        with st.form("detail_alert_form"):
            col1, col2 = st.columns([3, 1])
            with col1:
                target_price = st.number_input("Alert me when fare drops below (₹)",
                                             min_value=100, max_value=10000,
                                             value=int(stats['current'])-100 if stats else 1000, step=50)
            with col2:
                st.markdown("<br>", unsafe_allow_html=True)
                if st.form_submit_button("🔔 Set Alert", type="primary", use_container_width=True):
                    success, _ = add_alert(user_email, route.get('id'), service_id, target_price)
                    if success:
                        st.success(f"✅ Alert set! You'll be notified when fare drops below ₹{target_price}")
                    else:
                        st.error("Failed to set alert")

    # ===== RAW DATA =====
    with st.expander("🔍 View All Observations"):
        if not obs_df.empty:
            st.dataframe(obs_df.sort_values('observed_at', ascending=False), use_container_width=True, hide_index=True)
        else:
            st.info("No observations yet")

def render_add_route_page():
    st.title("➕ Add Route to Monitor")

    with st.form("add_route_form"):
        col1, col2 = st.columns(2)
        with col1:
            source = st.text_input("From", placeholder="e.g., Hyderabad")
            destination = st.text_input("To", placeholder="e.g., Tirupati")
        with col2:
            journey_date = st.date_input("Journey Date", min_value=date.today(), value=date.today() + timedelta(days=1))
            country = st.text_input("Country", value="India")

        if st.form_submit_button("➕ Add Route", type="primary"):
            if source and destination:
                success, _ = add_route(source, destination, journey_date.strftime('%Y-%m-%d'))
                if success: st.success(f"✅ Added {source} → {destination}"); st.cache_data.clear()
                else: st.error("Failed to add route")
            else:
                st.error("Enter both cities")

    # List routes
    st.markdown("---")
    routes_df = fetch_all_routes()
    if not routes_df.empty:
        st.dataframe(routes_df[['source','destination','journey_date','country','is_active']], use_container_width=True, hide_index=True)

def render_alerts_page():
    st.title("🔔 My Alerts")
    user_email = st.session_state.get('user_email', '')

    if not user_email:
        st.warning("Enter your email in the sidebar to manage alerts")
        return

    alerts_df = fetch_alerts(user_email)
    if alerts_df.empty:
        st.info("No active alerts. Go to **Search** to set price alerts.")
        return

    # Enrich with route/service info for display
    for _, alert in alerts_df.iterrows():
        with st.container():
            col1, col2, col3, col4 = st.columns([3,1,1,1])

            # Get route info
            route_resp = supabase.table('monitored_routes').select('source,destination,journey_date').eq('id', alert['route_id']).execute()
            route_str = "Unknown"
            if route_resp.data:
                r = route_resp.data[0]
                route_str = f"{r['source']} → {r['destination']} ({r['journey_date']})"

            # Get service info
            svc_resp = supabase.table('bus_services').select('operator_name,service_identifier,departure_time').eq('id', alert['service_id']).execute()
            svc_str = "Unknown Bus"
            if svc_resp.data:
                s = svc_resp.data[0]
                svc_str = f"{s['operator_name']} ({s['departure_time']})"

            with col1:
                st.markdown(f"**{route_str}**")
                st.caption(svc_str)
            with col2:
                st.metric("Target", f"₹{alert['target_price']:.0f}")
                st.caption(alert['alert_type'])
            with col3:
                st.metric("Status", "🟢 Active" if alert['is_active'] else "🔴 Inactive")
            with col4:
                if st.button("🗑️ Remove", key=f"rem_{alert['id']}"):
                    deactivate_alert(alert['id'])
                    st.cache_data.clear()
                    st.rerun()
            st.divider()

# ===== DATABASE OPERATIONS =====
def add_route(source, destination, journey_date, country="India"):
    """Add a new monitored route."""
    try:
        result = supabase.table('monitored_routes').upsert({
            'source': source.strip(),
            'destination': destination.strip(),
            'journey_date': journey_date,
            'country': country,
            'is_active': True
        }, on_conflict='source,destination,journey_date,country').execute()
        return True, result.data
    except Exception as e:
        return False, str(e)

def add_alert(user_email, route_id, service_id, target_price, alert_type="price_below"):
    """Add a price alert for a specific bus service."""
    try:
        result = supabase.table('alerts').insert({
            'user_email': user_email,
            'route_id': route_id,
            'service_id': service_id,
            'target_price': target_price,
            'alert_type': alert_type,  # 'price_drop', 'price_below', 'seat_available'
            'is_active': True
        }).execute()
        return True, result.data
    except Exception as e:
        return False, str(e)

def deactivate_alert(alert_id):
    """Deactivate an alert."""
    try:
        result = supabase.table('alerts').update({'is_active': False}).eq('id', alert_id).execute()
        return True, result.data
    except Exception as e:
        return False, str(e)

# ===== HELPER FUNCTIONS =====
def calculate_stats(df):
    """Calculate fare statistics."""
    if df.empty:
        return {}

    fares = df['fare'].dropna()
    if fares.empty:
        return {}

    return {
        'count': len(fares),
        'current': fares.iloc[0] if len(fares) > 0 else 0,
        'previous': fares.iloc[1] if len(fares) > 1 else 0,
        'min': fares.min(),
        'max': fares.max(),
        'mean': fares.mean(),
        'median': fares.median(),
        'std': fares.std(),
    }

def format_price_change(current, previous):
    """Format price change with color."""
    if previous == 0:
        return "—", "gray"

    pct = ((current - previous) / previous) * 100
    if pct > 0:
        return f"+{pct:.1f}% 📈", "red"
    elif pct < 0:
        return f"{pct:.1f}% 📉", "green"
    return "0% ➡️", "gray"

def get_badge_class(rec):
    return {'BOOK NOW': 'badge-book', 'WAIT': 'badge-wait', 'MONITOR': 'badge-monitor'}.get(rec, 'badge-monitor')

def get_badge_icon(rec):
    return {'BOOK NOW': '✅', 'WAIT': '⏳', 'MONITOR': '📊'}.get(rec, '📊')

def get_confidence_class(conf):
    if conf >= 70: return 'fill-high'
    elif conf >= 50: return 'fill-medium'
    return 'fill-low'

# ===== SESSION STATE INIT =====
def init_session_state():
    """Initialize session state variables."""
    defaults = {
        'page': 'landing',  # landing, results, detail
        'search_source': '',
        'search_dest': '',
        'search_date': date.today() + timedelta(days=1),
        'selected_route_id': None,
        'selected_service_id': None,
        'user_email': '',
        'search_submitted': False,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val

# ===== DATA FETCHING =====
@st.cache_data(ttl=300)  # Cache for 5 minutes
def fetch_all_routes():
    """Fetch all active monitored routes."""
    response = supabase.table('monitored_routes').select('*').eq('is_active', True).order('journey_date').execute()
    return pd.DataFrame(response.data) if response.data else pd.DataFrame()

@st.cache_data(ttl=300)
def fetch_services(route_id):
    """Fetch bus services for a route."""
    response = supabase.table('bus_services').select('*').eq('route_id', route_id).order('departure_time').execute()
    return pd.DataFrame(response.data) if response.data else pd.DataFrame()

@st.cache_data(ttl=300)
def fetch_observations(service_ids):
    """Fetch fare observations for given service IDs."""
    if not service_ids:
        return pd.DataFrame()

    response = supabase.table('fare_observations').select('*').in_('bus_service_id', service_ids).order('observed_at', desc=True).execute()
    df = pd.DataFrame(response.data) if response.data else pd.DataFrame()

    if not df.empty:
        # Handle various datetime formats from Supabase
        df['observed_at'] = pd.to_datetime(df['observed_at'], utc=True, errors='coerce')
        df['fare'] = pd.to_numeric(df['fare'], errors='coerce')

    return df

@st.cache_data(ttl=300)
def fetch_recommendations(service_ids):
    """Fetch latest recommendations."""
    if not service_ids:
        return pd.DataFrame()

    response = supabase.table('recommendations').select('*').in_('bus_service_id', service_ids).order('created_at', desc=True).execute()
    return pd.DataFrame(response.data) if response.data else pd.DataFrame()

@st.cache_data(ttl=300)
def fetch_alerts(user_email):
    """Fetch user alerts."""
    if not user_email:
        return pd.DataFrame()

    response = supabase.table('alerts').select('*').eq('user_email', user_email).eq('is_active', True).order('created_at', desc=True).execute()
    return pd.DataFrame(response.data) if response.data else pd.DataFrame()

# ===== MAIN =====
def main():
    init_session_state()

    # Sidebar
    with st.sidebar:
        st.markdown("### 🚌 Farelytics")
        st.caption("Smart fare predictions")
        st.markdown("---")

        st.session_state.user_email = st.text_input(
            "📧 Email for Alerts",
            value=st.session_state.user_email,
            placeholder="your@email.com"
        )

        if st.session_state.user_email:
            alerts_df = fetch_alerts(st.session_state.user_email)
            if not alerts_df.empty:
                st.metric("Active Alerts", len(alerts_df))

        st.markdown("---")
        if st.button("🔄 Refresh Data", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

        st.caption("Data updates every 2 hrs via GitHub Actions")

    # Route to appropriate page
    if st.session_state.page == 'landing':
        render_landing_page()
    elif st.session_state.page == 'results':
        render_results_page()
    elif st.session_state.page == 'detail':
        render_detail_page()
    elif st.session_state.page == 'add_route':
        render_add_route_page()
    elif st.session_state.page == 'alerts':
        render_alerts_page()

# ===== RUN =====
if __name__ == "__main__":
    init_session_state()
    main()