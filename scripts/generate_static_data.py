#!/usr/bin/env python3
"""
Generate static JSON files for GitHub Pages dashboard.
Reads from Supabase and writes JSON files to docs/data/
"""

import os
import sys
import json
from datetime import datetime, date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from supabase import create_client

# Setup
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")

def get_supabase():
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise ValueError("Supabase credentials not set")
    from supabase import create_client
    return create_client(SUPABASE_URL, SUPABASE_ANON_KEY)

def serialize_value(v):
    """Convert values to JSON-serializable types."""
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if hasattr(v, 'isoformat'):
        return v.isoformat()
    return v

def serialize_row(row):
    """Convert a row dict to JSON-serializable."""
    return {k: serialize_value(v) for k, v in row.items()}

def main():
    print("Generating static data files...")

    supabase = create_client(
        os.getenv("SUPABASE_URL"),
        os.getenv("SUPABASE_ANON_KEY")
    )

    os.makedirs("docs/data", exist_ok=True)

    # 1. Export all active routes
    print("Exporting routes...")
    routes = supabase.table('monitored_routes').select('*').eq('is_active', True).execute()
    routes_data = [serialize_row(r) for r in (routes.data or [])]

    with open('docs/data/routes.json', 'w') as f:
        json.dump({
            "generated_at": datetime.utcnow().isoformat() + 'Z',
            "count": len(routes_data),
            "routes": routes_data
        }, f, indent=2)
    print(f"  Exported {len(routes_data)} routes")

    # 2. Export all services with latest fare data
    print("Exporting services with latest fares...")
    services = supabase.table('bus_services').select('*').execute()
    services_data = services.data or []

    # Get latest observation for each service
    obs_result = supabase.table('fare_observations').select('*').order('observed_at', desc=True).execute()
    obs_by_service = {}
    for obs in (obs_result.data or []):
        sid = obs['bus_service_id']
        if sid not in obs_by_service:
            obs_by_service[sid] = obs

    # Merge latest fare into services
    enriched_services = []
    for svc in services_data:
        svc_serialized = serialize_row(svc)
        obs = obs_by_service.get(svc['id'])
        if obs:
            svc_serialized['latest_fare'] = obs.get('fare')
            svc_serialized['available_seats'] = obs.get('available_seats')
            svc_serialized['last_observed'] = obs.get('observed_at')
            svc_serialized['rating'] = obs.get('rating')
        enriched_services.append(svc_serialized)

    with open('docs/data/services.json', 'w') as f:
        json.dump({
            "generated_at": datetime.utcnow().isoformat() + 'Z',
            "count": len(enriched_services),
            "services": enriched_services
        }, f, indent=2)
    print(f"  Exported {len(enriched_services)} services")

    # 3. Export observations (last 100 per service)
    print("Exporting observations...")
    obs_result = supabase.table('fare_observations').select('*').order('observed_at', desc=True).limit(1000).execute()
    obs_data = [serialize_row(o) for o in (obs_result.data or [])]

    with open('docs/data/observations.json', 'w') as f:
        json.dump({
            "generated_at": datetime.utcnow().isoformat() + 'Z',
            "count": len(obs_data),
            "observations": obs_data
        }, f, indent=2)
    print(f"  Exported {len(obs_data)} observations")

    # 4. Export recommendations
    print("Exporting recommendations...")
    rec_result = supabase.table('recommendations').select('*').order('created_at', desc=True).limit(500).execute()
    rec_data = [serialize_row(r) for r in (rec_result.data or [])]

    with open('docs/data/recommendations.json', 'w') as f:
        json.dump({
            "generated_at": datetime.utcnow().isoformat() + 'Z',
            "count": len(rec_data),
            "recommendations": rec_data
        }, f, indent=2)
    print(f"  Exported {len(rec_data)} recommendations")

    # 5. Generate metadata
    with open('docs/data/meta.json', 'w') as f:
        json.dump({
            "generated_at": datetime.utcnow().isoformat() + 'Z',
            "version": "1.0",
            "description": "Farelytics static data for GitHub Pages dashboard"
        }, f, indent=2)

    print("\n✅ All static data files generated in docs/data/")

if __name__ == "__main__":
    import os
    import sys
    from datetime import datetime
    import json

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    from supabase import create_client

    main()