#!/usr/bin/env python3
"""
Farelytics Streamlit Dashboard
Deploy free on: https://streamlit.io/cloud
"""

import os
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta, date
from supabase import create_client

# Page config
st.set_page_config(
    page_title="Farelytics - Bus Fare Monitor",
    page_icon="🚌",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
<style>
    .metric-card {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        padding: 1rem;
        border-radius: 10px;
        color: white;
        text-align: center;
    }
    .alert-card {
        border-left: 4px solid #ff4b4b;
        padding: 1rem;
        margin: 0.5rem 0;
        background: #fff5f5;
        border-radius: 5px;
    }
    .success-card {
        border-left: 4px solid #00cc44;
        padding: 1rem;
        margin: 0.5rem 0;
        background: #f0fff4;
        border-radius: 5px;
    }
    .wait-card {
        border-left: 4px solid #ffaa00;
        padding: 1rem;
        margin: 0.5rem 0;
        background: #fffbf0;
        border-radius: 5px;
    }
    .stButton>button {
        width: 100%;
    }
    div[data-testid="stExpander"] summary {
        font-size: 1.1rem;
        font-weight: 600;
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
def fetch_routes():
    """Fetch all active monitored routes."""
    response = supabase.table('monitored_routes').select('*').eq('is_active', True).order('journey_date').execute()
    return pd.DataFrame(response.data) if response.data else pd.DataFrame()

@st.cache_data(ttl=300)
def fetch_all_routes():
    """Fetch all routes (including inactive)."""
    response = supabase.table('monitored_routes').select('*').order('journey_date').execute()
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
def fetch_alerts(user_email=None):
    """Fetch user alerts."""
    if user_email:
        response = supabase.table('alerts').select('*').eq('user_email', user_email).eq('is_active', True).order('created_at', desc=True).execute()
    else:
        response = supabase.table('alerts').select('*').eq('is_active', True).order('created_at', desc=True).execute()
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

def add_alert(user_email, route_id, service_id, target_price, alert_type="price_drop"):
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

# ===== MAIN APP =====
def main():
    # Initialize session state
    if 'page' not in st.session_state:
        st.session_state.page = "monitor"
    if 'user_email' not in st.session_state:
        st.session_state.user_email = ""

    # Sidebar
    st.sidebar.title("🚌 Farelytics")
    st.sidebar.caption("Bus Fare Tracking & Prediction")

    # User email for alerts
    st.session_state.user_email = st.sidebar.text_input(
        "📧 Your Email (for alerts)",
        value=st.session_state.user_email,
        placeholder="your@email.com",
        help="Enter email to receive price alerts"
    )

    # Navigation
    st.sidebar.markdown("---")
    page = st.sidebar.radio(
        "Navigation",
        ["🏠 Monitor", "➕ Add Route", "🔍 Search & Alert", "🔔 My Alerts"],
        index=["monitor", "add_route", "search", "alerts"].index(st.session_state.page)
    )
    st.session_state.page = ["monitor", "add_route", "search", "alerts"][["🏠 Monitor", "➕ Add Route", "🔍 Search & Alert", "🔔 My Alerts"].index(page)]

    # Auto-refresh
    st.sidebar.markdown("---")
    auto_refresh = st.sidebar.checkbox("Auto-refresh (5 min)", value=True)
    if auto_refresh:
        st.sidebar.caption("Data refreshes every 5 minutes")

    if st.sidebar.button("🔄 Refresh Now"):
        st.cache_data.clear()
        st.rerun()

    # Pipeline status
    st.sidebar.markdown("---")
    st.sidebar.markdown("**Pipeline Status**")
    st.sidebar.caption("Runs every 2 hours (UTC)")
    st.sidebar.caption("Last run: Check GitHub Actions")

    # ===== PAGE: MONITOR =====
    if st.session_state.page == "monitor":
        show_monitor_page()

    # ===== PAGE: ADD ROUTE =====
    elif st.session_state.page == "add_route":
        show_add_route_page()

    # ===== PAGE: SEARCH & ALERT =====
    elif st.session_state.page == "search":
        show_search_page()

    # ===== PAGE: MY ALERTS =====
    elif st.session_state.page == "alerts":
        show_alerts_page()

# ===== PAGE: MONITOR =====
def show_monitor_page():
    st.title("🚌 Farelytics Dashboard")
    st.caption("Real-time bus fare monitoring & price predictions")

    # Fetch routes
    routes_df = fetch_routes()

    if routes_df.empty:
        st.warning("No active routes configured. Go to **➕ Add Route** to add routes.")
        return

    # Route selector
    route_options = {
        f"{row['source']} → {row['destination']} ({row['journey_date']})": row['id']
        for _, row in routes_df.iterrows()
    }

    selected_route_label = st.selectbox(
        "Select Route",
        options=list(route_options.keys()),
        index=0
    )
    selected_route_id = route_options[selected_route_label]

    # Get route info
    route_info = routes_df[routes_df['id'] == selected_route_id].iloc[0]

    # Fetch services for selected route
    services_df = fetch_services(selected_route_id)

    if services_df.empty:
        st.info("No bus services found for this route yet. Wait for next GitHub Actions run (every 2 hours).")
        with st.expander("Debug: Check route in database"):
            st.json(route_info.to_dict())
        return

    # Fetch observations
    service_ids = services_df['id'].tolist()
    obs_df = fetch_observations(service_ids)
    rec_df = fetch_recommendations(service_ids)

    # ===== OVERVIEW METRICS =====
    st.markdown("## 📊 Route Overview")

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric("Route", f"{route_info['source']} → {route_info['destination']}")

    with col2:
        st.metric("Journey Date", str(route_info['journey_date']))

    with col3:
        st.metric("Services Found", len(services_df))

    with col4:
        total_obs = len(obs_df) if not obs_df.empty else 0
        st.metric("Total Observations", total_obs)

    # ===== SERVICES TABLE =====
    st.markdown("## 🚌 Bus Services & Current Fares")

    if not obs_df.empty:
        # Get latest observation per service
        latest_obs = obs_df.sort_values('observed_at').groupby('bus_service_id').last().reset_index()

        # Merge with services
        display_df = services_df.merge(
            latest_obs[['bus_service_id', 'fare', 'available_seats', 'observed_at', 'rating']],
            left_on='id', right_on='bus_service_id',
            how='left'
        )
    else:
        display_df = services_df.copy()
        display_df['fare'] = None
        display_df['available_seats'] = None
        display_df['observed_at'] = None
        display_df['rating'] = None

    # Add recommendation
    if not rec_df.empty:
        latest_rec = rec_df.sort_values('created_at').groupby('bus_service_id').last().reset_index()
        display_df = display_df.merge(
            latest_rec[['bus_service_id', 'recommendation', 'confidence', 'reason']],
            left_on='id', right_on='bus_service_id',
            how='left',
            suffixes=('', '_rec')
        )
    else:
        # Add empty recommendation columns if no recommendations exist
        display_df['recommendation'] = None
        display_df['confidence'] = None

    # Format for display
    display_cols = ['operator_name', 'service_identifier', 'bus_type', 'departure_time', 'arrival_time',
                    'fare', 'available_seats', 'rating', 'recommendation', 'confidence']

    # Style the dataframe
    def highlight_recommendation(val):
        if val == 'BOOK NOW':
            return 'background-color: #d4edda; color: #155724; font-weight: bold'
        elif val == 'WAIT':
            return 'background-color: #fff3cd; color: #856404; font-weight: bold'
        elif val == 'MONITOR':
            return 'background-color: #cfe2f3; color: #004085; font-weight: bold'
        return ''

    st.dataframe(
        display_df[display_cols].style.applymap(highlight_recommendation, subset=['recommendation']),
        use_container_width=True,
        hide_index=True
    )

    # ===== PRICE HISTORY CHARTS =====
    st.markdown("## 📈 Price History")

    if not obs_df.empty:
        # Service selector for detailed view
        service_labels = {}
        for _, s in services_df.iterrows():
            label = f"{s['operator_name']} - {s['service_identifier']} ({s['departure_time']})"
            service_labels[label] = s['id']

        selected_service_label = st.selectbox(
            "Select Service for Detail",
            options=list(service_labels.keys()),
            key="service_detail"
        )
        selected_service_id = service_labels[selected_service_label]

        # Filter observations for selected service
        service_obs = obs_df[obs_df['bus_service_id'] == selected_service_id].sort_values('observed_at')

        if len(service_obs) > 1:
            # Price trend chart
            fig = go.Figure()

            fig.add_trace(go.Scatter(
                x=service_obs['observed_at'],
                y=service_obs['fare'],
                mode='lines+markers',
                name='Fare (₹)',
                line=dict(color='#667eea', width=3),
                marker=dict(size=8)
            ))

            # Add trend line if enough points
            if len(service_obs) >= 3:
                z = pd.Series(service_obs['fare'].values).rolling(2).mean()
                fig.add_trace(go.Scatter(
                    x=service_obs['observed_at'],
                    y=z,
                    mode='lines',
                    name='Trend (MA2)',
                    line=dict(color='#ff6b6b', width=2, dash='dash')
                ))

            fig.update_layout(
                title=f"Price History - {selected_service_label}",
                xaxis_title="Time",
                yaxis_title="Fare (₹)",
                hovermode='x unified',
                height=400,
                template="plotly_white"
            )

            st.plotly_chart(fig, use_container_width=True)

            # Statistics
            stats = calculate_stats(service_obs)
            if stats:
                col1, col2, col3, col4, col5 = st.columns(5)
                col1.metric("Current", f"₹{stats['current']:.0f}")
                col2.metric("Previous", f"₹{stats['previous']:.0f}")
                col3.metric("Min", f"₹{stats['min']:.0f}")
                col4.metric("Max", f"₹{stats['max']:.0f}")
                col5.metric("Avg", f"₹{stats['mean']:.0f}")

                # Price change
                change_text, change_color = format_price_change(stats['current'], stats['previous'])
                st.markdown(f"<h4 style='color:{change_color}'>Change: {change_text}</h4>", unsafe_allow_html=True)

                # Seats availability
                if 'available_seats' in service_obs.columns:
                    latest_seats = service_obs['available_seats'].dropna()
                    if not latest_seats.empty:
                        st.metric("Latest Seats Available", int(latest_seats.iloc[0]))

        else:
            st.info("Need at least 2 observations to show price trend. Wait for next monitoring run.")

    else:
        st.info("No fare observations yet. The GitHub Actions workflow runs every 2 hours.")

    # ===== RECOMMENDATIONS =====
    st.markdown("## 🎯 Recommendations")

    if not rec_df.empty:
        latest_recs = rec_df.sort_values('created_at').groupby('bus_service_id').last().reset_index()

        for _, rec in latest_recs.iterrows():
            # Find service info
            svc = services_df[services_df['id'] == rec['bus_service_id']]
            if not svc.empty:
                svc_info = svc.iloc[0]
                label = f"{svc_info['operator_name']} - {svc_info['service_identifier']} ({svc_info['departure_time']})"
            else:
                label = "Unknown Service"

            rec_type = rec['recommendation']
            confidence = rec.get('confidence', 0)
            reason = rec.get('reason', 'No reason provided')

            # Card styling
            if rec_type == 'BOOK NOW':
                card_class = "success-card"
                icon = "✅"
            elif rec_type == 'WAIT':
                card_class = "wait-card"
                icon = "⏳"
            else:
                card_class = "alert-card"
                icon = "📊"

            st.markdown(f"""
            <div class="{card_class}">
                <strong>{icon} {rec_type}</strong> - {label}<br>
                <small>Confidence: {confidence}% | {reason}</small>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.info("No recommendations yet. Need at least 3 observations per service.")

    # ===== RAW DATA EXPLORER =====
    with st.expander("🔍 Raw Data Explorer"):
        tab1, tab2, tab3, tab4 = st.tabs(["Observations", "Services", "Recommendations", "Routes"])

        with tab1:
            if not obs_df.empty:
                st.dataframe(obs_df.sort_values('observed_at', ascending=False), use_container_width=True)
            else:
                st.info("No observations")

        with tab2:
            if not services_df.empty:
                st.dataframe(services_df, use_container_width=True)
            else:
                st.info("No services")

        with tab3:
            if not rec_df.empty:
                st.dataframe(rec_df, use_container_width=True)
            else:
                st.info("No recommendations")

        with tab4:
            st.dataframe(fetch_all_routes(), use_container_width=True)

# ===== PAGE: ADD ROUTE =====
def show_add_route_page():
    st.title("➕ Add New Route")
    st.caption("Add a new bus route to monitor")

    with st.form("add_route_form"):
        col1, col2 = st.columns(2)
        with col1:
            source = st.text_input("Source City", placeholder="e.g., Hyderabad")
            destination = st.text_input("Destination City", placeholder="e.g., Tirupati")
        with col2:
            journey_date = st.date_input("Journey Date", min_value=date.today(), value=date.today() + timedelta(days=1))
            country = st.text_input("Country", value="India")

        submitted = st.form_submit_button("➕ Add Route", type="primary")

        if submitted:
            if not source or not destination:
                st.error("Please enter both source and destination cities")
            else:
                journey_date_str = journey_date.strftime('%Y-%m-%d')
                success, result = add_route(source, destination, journey_date.strftime('%Y-%m-%d'))
                if success:
                    st.success(f"✅ Route added: {source} → {destination} on {journey_date_str}")
                    st.cache_data.clear()
                else:
                    st.error(f"Error: {result}")

    # Show existing routes
    st.markdown("---")
    st.subheader("Existing Routes")
    routes_df = fetch_all_routes()
    if not routes_df.empty:
        st.dataframe(routes_df[['source', 'destination', 'journey_date', 'country', 'is_active']], use_container_width=True, hide_index=True)
    else:
        st.info("No routes configured yet.")

# ===== PAGE: SEARCH & ALERT =====
def show_search_page():
    st.title("🔍 Search Routes & Set Alerts")
    st.caption("Enter your journey details to find buses and set price alerts")

    # Step 1: Enter journey details
    st.markdown("### Step 1: Enter Journey Details")
    with st.form("search_form"):
        col1, col2, col3 = st.columns(3)
        with col1:
            source = st.text_input("From", placeholder="e.g., Hyderabad", key="search_source")
        with col2:
            destination = st.text_input("To", placeholder="e.g., Tirupati", key="search_dest")
        with col3:
            journey_date = st.date_input("Journey Date", min_value=date.today(), value=date.today() + timedelta(days=1), key="search_date")

        search_submitted = st.form_submit_button("🔍 Search Buses", type="primary")

    if search_submitted:
        if not source or not destination:
            st.error("Please enter both source and destination")
        else:
            # Check if route exists in monitored routes
            journey_date_str = journey_date.strftime('%Y-%m-%d')
            routes_df = fetch_all_routes()
            matching_routes = routes_df[
                (routes_df['source'].str.lower() == source.lower()) &
                (routes_df['destination'].str.lower() == destination.lower()) &
                (routes_df['journey_date'] == journey_date_str)
            ]

            if matching_routes.empty:
                st.warning(f"Route {source} → {destination} on {journey_date_str} is not being monitored yet.")
                if st.button("➕ Add this route to monitoring"):
                    success, _ = add_route(source, destination, journey_date_str)
                    if success:
                        st.success("Route added! Click search again to see buses.")
                        st.rerun()
                    else:
                        st.error("Failed to add route")
            else:
                st.session_state['search_route_id'] = matching_routes.iloc[0]['id']
                st.session_state['search_source'] = source
                st.session_state['search_dest'] = destination
                st.session_state['search_date'] = journey_date_str
                st.success(f"✅ Found route! Showing buses for {source} → {destination} on {journey_date_str}")

    # Step 2: Show buses and set alerts
    if 'search_route_id' in st.session_state:
        route_id = st.session_state['search_route_id']
        source = st.session_state['search_source']
        destination = st.session_state['search_dest']
        journey_date = st.session_state['search_date']

        st.markdown("---")
        st.markdown(f"### Step 2: Select Bus for {source} → {destination} on {journey_date}")

        # Fetch services
        services_df = fetch_services(route_id)

        if services_df.empty:
            st.info("No bus services found yet. The monitoring runs every 2 hours. Check back later!")
        else:
            # Fetch observations
            service_ids = services_df['id'].tolist()
            obs_df = fetch_observations(service_ids)
            rec_df = fetch_recommendations(service_ids)

            # Merge services with latest data
            if not obs_df.empty:
                latest_obs = obs_df.sort_values('observed_at').groupby('bus_service_id').last().reset_index()
                display_df = services_df.merge(
                    latest_obs[['bus_service_id', 'fare', 'available_seats', 'observed_at', 'rating']],
                    left_on='id', right_on='bus_service_id',
                    how='left'
                )
            else:
                display_df = services_df.copy()
                display_df['fare'] = None
                display_df['available_seats'] = None
                display_df['observed_at'] = None
                display_df['rating'] = None

            if not rec_df.empty:
                latest_rec = rec_df.sort_values('created_at').groupby('bus_service_id').last().reset_index()
                display_df = display_df.merge(
                    latest_rec[['bus_service_id', 'recommendation', 'confidence', 'reason']],
                    left_on='id', right_on='bus_service_id',
                    how='left',
                    suffixes=('', '_rec')
                )

            # Display buses with alert buttons
            for _, bus in display_df.iterrows():
                with st.container():
                    col1, col2, col3, col4 = st.columns([3, 1, 1, 1])
                    with col1:
                        rec_text = bus.get('recommendation', '—')
                        rec_class = ""
                        if rec_text == 'BOOK NOW':
                            rec_class = "🟢"
                        elif rec_text == 'WAIT':
                            rec_class = "🟡"
                        elif rec_text == 'MONITOR':
                            rec_class = "🔵"
                        st.markdown(f"**{bus['operator_name']}** ({bus['service_identifier']}) - {bus['bus_type']}")
                        st.caption(f"{bus['departure_time']} → {bus['arrival_time']} | {rec_class} {rec_text}")

                    with col2:
                        if pd.notna(bus.get('fare')):
                            st.metric("Fare", f"₹{bus['fare']:.0f}")
                        else:
                            st.metric("Fare", "—")

                    with col3:
                        if pd.notna(bus.get('available_seats')):
                            seats = int(bus['available_seats'])
                            color = "green" if seats > 10 else "orange" if seats > 5 else "red"
                            st.markdown(f"<span style='color:{color}'>{seats} seats</span>", unsafe_allow_html=True)
                        else:
                            st.metric("Seats", "—")

                    with col4:
                        # Alert button
                        user_email = st.session_state.get('user_email', '')
                        if not user_email:
                            st.warning("Enter email in sidebar")
                        else:
                            target_price = st.number_input(
                                "Target Price (₹)",
                                min_value=100,
                                max_value=10000,
                                value=int(bus.get('fare', 1000)) - 100 if pd.notna(bus.get('fare')) else 1000,
                                step=50,
                                key=f"target_{bus['id']}"
                            )
                            if st.button("🔔 Set Alert", key=f"alert_{bus['id']}", type="primary"):
                                if user_email:
                                    success, result = add_alert(
                                        user_email=user_email,
                                        route_id=route_id,
                                        service_id=bus['id'],
                                        target_price=target_price,
                                        alert_type="price_below"
                                    )
                                    if success:
                                        st.success(f"Alert set! You'll be notified when fare drops below ₹{target_price}")
                                    else:
                                        st.error(f"Error: {result}")
                                else:
                                    st.warning("Enter email in sidebar")

                    st.divider()

            # Show recommendations
            if not rec_df.empty:
                st.markdown("### 🎯 Recommendations")
                latest_recs = rec_df.sort_values('created_at').groupby('bus_service_id').last().reset_index()
                for _, rec in latest_recs.iterrows():
                    svc = display_df[display_df['id'] == rec['bus_service_id']]
                    if not svc.empty:
                        svc_info = svc.iloc[0]
                        label = f"{svc_info['operator_name']} - {svc_info['service_identifier']}"
                    else:
                        label = "Unknown"

                    rec_type = rec['recommendation']
                    confidence = rec.get('confidence', 0)
                    reason = rec.get('reason', 'No reason')

                    if rec_type == 'BOOK NOW':
                        st.success(f"✅ **{rec_type}** - {label} ({confidence}%) - {reason}")
                    elif rec_type == 'WAIT':
                        st.warning(f"⏳ **{rec_type}** - {label} ({confidence}%) - {reason}")
                    else:
                        st.info(f"📊 **{rec_type}** - {label} ({confidence}%) - {reason}")

# ===== PAGE: MY ALERTS =====
def show_alerts_page():
    st.title("🔔 My Price Alerts")
    st.caption("Manage your price drop alerts")

    user_email = st.session_state.get('user_email', '')

    if not user_email:
        st.warning("Please enter your email in the sidebar to view and manage alerts.")
        return

    # Fetch user alerts
    alerts_df = fetch_alerts(user_email)

    if alerts_df.empty:
        st.info("No active alerts. Go to **🔍 Search & Alert** to set price alerts.")
        return

    # Fetch route and service info for display
    route_ids = alerts_df['route_id'].unique().tolist()
    routes_df = pd.DataFrame()
    if route_ids:
        all_routes = fetch_all_routes()
        routes_df = all_routes[all_routes['id'].isin(route_ids)][['id', 'source', 'destination', 'journey_date']]

    service_ids = alerts_df['service_id'].unique().tolist()
    services_df = pd.DataFrame()
    if service_ids:
        services_list = []
        for sid in service_ids:
            # Fetch service info
            try:
                resp = supabase.table('bus_services').select('*').eq('id', sid).execute()
                if resp.data:
                    services_list.append(resp.data[0])
            except:
                pass
        if services_list:
            services_df = pd.DataFrame(services_list)

    # Display alerts
    for _, alert in alerts_df.iterrows():
        with st.container():
            col1, col2, col3, col4 = st.columns([3, 1, 1, 1])

            # Find route info
            route_info = routes_df[routes_df['id'] == alert['route_id']]
            service_info = services_df[services_df['id'] == alert['service_id']]

            with col1:
                route_str = "Unknown Route"
                if not route_info.empty:
                    route_str = f"{route_info.iloc[0]['source']} → {route_info.iloc[0]['destination']} ({route_info.iloc[0]['journey_date']})"
                svc_str = "Unknown Bus"
                if not service_info.empty:
                    svc_str = f"{service_info.iloc[0]['operator_name']} ({service_info.iloc[0]['departure_time']})"
                st.markdown(f"**{route_str}**")
                st.caption(f"{svc_str}")

            with col2:
                st.metric("Target Price", f"₹{alert['target_price']:.0f}")
                st.caption(f"Type: {alert['alert_type']}")

            with col3:
                st.metric("Status", "Active" if alert['is_active'] else "Inactive")
                st.caption(f"Created: {alert['created_at'][:10]}")

            with col4:
                if st.button("🗑️ Remove", key=f"remove_{alert['id']}", type="secondary"):
                    success, _ = deactivate_alert(alert['id'])
                    if success:
                        st.success("Alert removed!")
                        st.cache_data.clear()
                        st.rerun()
                    else:
                        st.error("Failed to remove alert")

            st.divider()

    # Summary
    st.markdown(f"**Total Active Alerts: {len(alerts_df)}**")

# ===== RUN =====
if __name__ == "__main__":
    main()