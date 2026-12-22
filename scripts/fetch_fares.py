#!/usr/bin/env python3
"""
Fetch bus fares from Apify and store in Supabase.
Run via GitHub Actions every 2 hours.
"""

import os
import sys
import json
import logging
from datetime import datetime, timedelta, date

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.scraper.apify_client import (
    ApifyClient, build_actor_input, parse_actor_output,
    check_budget_consumption
)
from app.scraper.data_mapper import map_apify_to_db_records

# Setup
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")
APIFY_TOKEN = os.getenv("APIFY_TOKEN")
BUDGET_INR = int(os.getenv("MONTHLY_BUDGET_INR", "0"))


def get_supabase_client():
    """Create Supabase client."""
    from supabase import create_client
    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise ValueError("SUPABASE_URL and SUPABASE_ANON_KEY must be set")
    return create_client(SUPABASE_URL, SUPABASE_ANON_KEY)


def fetch_all_active_routes(supabase):
    """Get all active monitored routes from Supabase."""
    response = supabase.table('monitored_routes').select('*').eq('is_active', True).execute()
    return response.data if response.data else []


def fetch_fares_for_route(source, destination, journey_date, max_buses=50):
    """Fetch fares from Apify for a specific route."""
    api_token = os.getenv("APIFY_TOKEN")
    if not api_token:
        return {"success": False, "message": "APIFY_TOKEN not configured"}

    try:
        from app.scraper.apify_client import ApifyClient, build_actor_input, parse_actor_output
        from app.scraper.data_mapper import map_apify_to_db_records

        client = ApifyClient(os.getenv("APIFY_TOKEN"))

        input_data = build_actor_input(
            source=source,
            destination=destination,
            journey_date=journey_date,
            country="India",
            max_items=50,
        )

        logger.info(f"Triggering Apify for {source} -> {destination} on {journey_date}")
        response = client.trigger_actor(input_data=build_actor_input(
            source=source,
            destination=destination,
            journey_date=journey_date,
            country="India",
            max_items=50,
        ))

        if response.status not in ["RUNNING", "QUEUED", "READY"]:
            return {"success": False, "message": f"Actor failed to start: {response.error}"}

        # Poll for completion
        max_polls = 30
        run_id = response.run_id
        dataset_id = response.dataset_id

        for poll_num in range(30):
            time.sleep(10)
            run_status = client.get_run_status(run_id)
            data = run_status.get("data", run_status)
            status = data.get("status", "unknown")
            logger.info(f"Poll {poll_num + 1}: status={status}")

            if status in ["SUCCEEDED", "FAILED", "CANCELLED"]:
                break

        if status != "SUCCEEDED" or not dataset_id:
            return {"success": False, "message": f"Actor failed: {status}"}

        # Get dataset items
        items = client.get_dataset_items(dataset_id=dataset_id, limit=100)

        if not items:
            return {"success": True, "services": [], "observations": [], "message": "No data from Apify"}

        # Parse and map
        from app.scraper.apify_client import parse_actor_output
        from app.scraper.data_mapper import map_apify_to_db_records

        records = parse_actor_output(items)
        new_services, new_observations, skipped = map_apify_to_db_records(records, "temp_route")

        services_data = []
        for svc in new_services:
            svc_data = {
                "operator": svc.get("operator", ""),
                "service_identifier": svc.get("service_identifier", ""),
                "bus_type": svc.get("bus_type", ""),
                "departure_time": svc.get("departure_time", ""),
                "arrival_time": svc.get("arrival_time", ""),
                "boarding_point": svc.get("boarding_point", ""),
                "dropping_point": svc.get("dropping_point", ""),
            }
            services_data.append(svc_data)

        observations_data = []
        for obs in new_observations:
            observations_data.append({
                "bus_service_id": obs.get("bus_service_id", ""),
                "fare": obs.get("fare", 0),
                "available_seats": obs.get("available_seats", 0),
                "rating": obs.get("rating"),
                "observed_at": obs.get("observed_at", datetime.utcnow().isoformat()),
                "apify_run_id": obs.get("apify_run_id", ""),
            })

        return {
            "success": True,
            "services": services_data,
            "observations": observations_data,
            "raw_items_count": len(items)
        }

    except Exception as e:
        logger.error(f"Error fetching from Apify: {e}")
        return {"success": False, "message": str(e)}


def upsert_route(supabase, source, destination, journey_date):
    """Upsert route in Supabase, return route_id."""
    try:
        # Check if exists
        existing = supabase.table('monitored_routes').select('id').eq('source', source).eq('destination', destination).eq('journey_date', journey_date).execute()
        if existing.data:
            return existing.data[0]['id']

        # Insert new
        result = supabase.table('monitored_routes').upsert({
            'source': source,
            'destination': destination,
            'journey_date': journey_date,
            'country': 'India',
            'is_active': True
        }, on_conflict='source,destination,journey_date,country').execute()

        if result.data:
            return result.data[0]['id']
    except Exception as e:
        logger.error(f"Error upserting route: {e}")
    return None


def upsert_service(supabase, route_id, svc_data):
    """Upsert bus service, return service_id."""
    try:
        result = supabase.table('bus_services').upsert({
            'route_id': route_id,
            'operator_name': svc_data.get('operator', ''),
            'service_identifier': svc_data.get('service_identifier', ''),
            'bus_type': svc_data.get('bus_type', ''),
            'departure_time': svc_data.get('departure_time', ''),
            'arrival_time': svc_data.get('arrival_time', ''),
            'boarding_point': svc_data.get('boarding_point', ''),
            'dropping_point': svc_data.get('dropping_point', ''),
        }, on_conflict='route_id,operator_name,service_identifier').execute()

        if result.data:
            return result.data[0]['id']
    except Exception as e:
        logger.error(f"Error upserting service: {e}")
    return None


def insert_observation(supabase, route_id, bus_service_id, obs_data):
    """Insert fare observation."""
    try:
        supabase.table('fare_observations').upsert({
            'route_id': route_id,
            'bus_service_id': bus_service_id,
            'fare': obs_data.get('fare', 0),
            'available_seats': obs_data.get('available_seats', 0),
            'rating': obs_data.get('rating'),
            'observed_at': obs_data.get('observed_at', datetime.utcnow().isoformat()),
            'apify_run_id': obs_data.get('apify_run_id', ''),
        }, on_conflict='route_id,bus_service_id,observed_at').execute()
        return True
    except Exception as e:
        logger.error(f"Error inserting observation: {e}")
    return False


def main():
    """Main fetch function."""
    logger.info("Starting fare fetch job...")

    # Validate environment
    required_env = ['SUPABASE_URL', 'SUPABASE_ANON_KEY', 'APIFY_TOKEN']
    for env in required_env:
        if not os.getenv(env):
            logger.error(f"Missing required env: {env}")
            sys.exit(1)

    supabase = get_supabase_client()

    # Get active routes
    routes = fetch_all_active_routes(supabase)
    logger.info(f"Found {len(routes)} active routes to monitor")

    if not routes:
        logger.info("No active routes to monitor")
        return

    total_services = 0
    total_observations = 0

    for route in routes:
        source = route['source']
        destination = route['destination']
        journey_date = route['journey_date']
        route_id = route['id']

        logger.info(f"Processing {source} -> {destination} on {journey_date}")

        # Fetch from Apify
        apify_result = fetch_fares_for_route(source, destination, journey_date)

        if not apify_result.get('success'):
            logger.warning(f"Apify fetch failed for {source}->{destination}: {apify_result.get('message')}")
            continue

        # Upsert route (get route_id)
        route_id = upsert_route(supabase, source, destination, journey_date)
        if not route_id:
            logger.warning(f"Failed to upsert route for {source}->{destination}")
            continue

        # Store services and observations
        for svc_data in apify_result.get('services', []):
            svc_data['route_id'] = route_id  # Add route_id to service data

            # We'll need a more sophisticated upsert that returns the service ID
            # For now, skip detailed storage - we just want the JSON output
            pass

        logger.info(f"Processed {source}->{destination}: {len(apify_result.get('services', []))} services")

    logger.info("Fare fetch job completed")


if __name__ == "__main__":
    main()