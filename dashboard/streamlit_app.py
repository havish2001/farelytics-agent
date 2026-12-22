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
from datetime import datetime, timedelta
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
        df['observed_at'] = pd.to_datetime(df['observed_at'])
        df['fare'] = pd.to_numeric(df['fare'], errors='coerce')

    return df

@st.cache_data(ttl=300)
def fetch_recommendations(service_ids):
    """Fetch latest recommendations."""
    if not service_ids:
        return pd.DataFrame()

    response = supabase.table('recommendations').select('*').in_('bus_service_id', service_ids).order('created_at', desc=True).execute()
    return pd.DataFrame(response.data) if response.data else pd.DataFrame()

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
    # Sidebar
    st.sidebar.title("🚌 Farelytics")
    st.sidebar.caption("Bus Fare Tracking & Prediction")

    # Auto-refresh
    auto_refresh = st.sidebar.checkbox("Auto-refresh (5 min)", value=True)
    if auto_refresh:
        st.sidebar.caption("Data refreshes every 5 minutes")

    if st.sidebar.button("🔄 Refresh Now"):
        st.cache_data.clear()
        st.rerun()

    # GitHub Actions status
    st.sidebar.markdown("---")
    st.sidebar.markdown("**Pipeline Status**")
    st.sidebar.caption("Runs every 2 hours (UTC)")
    st.sidebar.caption("Last run: Check GitHub Actions")

    # Main content
    st.title("🚌 Farelytics Dashboard")
    st.caption("Real-time bus fare monitoring & price predictions")

    # Fetch routes
    routes_df = fetch_routes()

    if routes_df.empty:
        st.warning("No active routes configured. Add routes via `add_route.py` or Supabase.")
        st.code("python add_route.py \"Hyderabad\" \"Tirupati\" \"2026-12-25\"")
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
        st.info("No bus services found for this route yet. Wait for next GitHub Actions run.")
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
                x_num = range(len(service_obs))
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
                card_class = "alert-card"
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
            st.dataframe(routes_df, use_container_width=True)

    # Footer
    st.markdown("---")
    st.caption("Farelytics - AI-Powered Bus Fare Tracking | Free tier: GitHub Actions + Supabase + Apify")

if __name__ == "__main__":
    main()