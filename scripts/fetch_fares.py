#!/usr/bin/env python3
"""
Fetch bus fares from Apify and store in Supabase.
Run via GitHub Actions every 2 hours.
"""

import os
import sys
import time
import logging
from datetime import datetime

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    force=True
)
logger = logging.getLogger(__name__)


def main():
    """Main fetch function."""
    logger.info("=" * 60)
    logger.info("Starting Farelytics fare fetch job")
    logger.info("=" * 60)

    # Validate environment
    required_env = ['SUPABASE_URL', 'SUPABASE_ANON_KEY', 'APIFY_TOKEN']
    missing = [env for env in required_env if not os.getenv(env)]
    if missing:
        logger.error(f"Missing required environment variables: {missing}")
        sys.exit(1)

    # Import after env validation
    try:
        from supabase import create_client
        from app.scraper.apify_client import ApifyClient, build_actor_input, parse_actor_output
        from app.scraper.data_mapper import map_apify_to_db_records
    except ImportError as e:
        logger.error(f"Import error: {e}")
        sys.exit(1)

    SUPABASE_URL = os.getenv("SUPABASE_URL")
    SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")
    APIFY_TOKEN = os.getenv("APIFY_TOKEN")
    BUDGET_INR = int(os.getenv("MONTHLY_BUDGET_INR", "0"))

    # Create Supabase client
    try:
        supabase = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_ANON_KEY"))
        logger.info("Supabase client created successfully")
    except Exception as e:
        logger.error(f"Failed to create Supabase client: {e}")
        sys.exit(1)

    # Get active routes
    try:
        routes_response = supabase.table('monitored_routes').select('*').eq('is_active', True).execute()
        routes = routes_response.data if routes_response.data else []
        logger.info(f"Found {len(routes)} active routes to monitor")
    except Exception as e:
        logger.error(f"Failed to fetch routes: {e}")
        sys.exit(1)

    if not routes:
        logger.info("No active routes to monitor")
        return

    # Initialize Apify client
    try:
        apify_client = ApifyClient(os.getenv("APIFY_TOKEN"))
    except Exception as e:
        logger.error(f"Failed to initialize Apify client: {e}")
        sys.exit(1)

    total_services = 0
    total_observations = 0

    for route in routes:
        source = route['source']
        destination = route['destination']
        journey_date = route['journey_date']
        route_db_id = route['id']

        logger.info(f"Processing route: {source} -> {destination} on {journey_date}")

        try:
            # Build actor input
            input_data = build_actor_input(
                source=source,
                destination=destination,
                journey_date=journey_date,
                country="India",
                max_items=50,
            )

            # Trigger Apify Actor
            logger.info(f"Triggering Apify Actor for {source} -> {destination} on {journey_date}")
            response = ApifyClient(os.getenv("APIFY_TOKEN")).trigger_actor(input_data=input_data)

            if response.status not in ["RUNNING", "QUEUED", "READY"]:
                logger.warning(f"Actor failed to start: status={response.status}, error={response.error}")
                continue

            # Poll for completion
            run_id = response.run_id
            dataset_id = response.dataset_id

            for poll_num in range(30):
                time.sleep(10)
                run_status = ApifyClient(os.getenv("APIFY_TOKEN")).get_run_status(run_id)
                data = run_status.get("data", run_status)
                status = data.get("status", "unknown")
                logger.info(f"Poll {poll_num + 1}: status={status}")

                if status in ["SUCCEEDED", "FAILED", "CANCELLED"]:
                    break

            if status != "SUCCEEDED" or not response.dataset_id:
                logger.warning(f"Actor failed: status={status}")
                continue

            # Get dataset items
            client = ApifyClient(os.getenv("APIFY_TOKEN"))
            items = client.get_dataset_items(dataset_id=response.dataset_id, limit=100)

            if not items:
                logger.warning("No data returned from Apify")
                continue

            logger.info(f"Retrieved {len(items)} raw items from Apify")

            # Parse and map
            from app.scraper.apify_client import parse_actor_output
            from app.scraper.data_mapper import map_apify_to_db_records

            records = parse_actor_output(items)
            logger.info(f"Parsed {len(records)} normalized records from Apify")

            # Map to database records
            new_services, new_observations, skipped = map_apify_to_db_records(records, f"route_{route_db_id}")

            # Upsert route
            route_upsert = supabase.table('monitored_routes').upsert({
                'source': source.strip(),
                'destination': destination.strip(),
                'journey_date': journey_date,
                'country': 'India',
                'is_active': True
            }, on_conflict='source,destination,journey_date,country').execute()

            route_id = None
            if route_upsert.data:
                route_id = route_upsert.data[0]['id']
            else:
                existing = supabase.table('monitored_routes').select('id').eq('source', source).eq('destination', destination).eq('journey_date', journey_date).execute()
                if existing.data:
                    route_id = existing.data[0]['id']

            if not route_id:
                logger.warning(f"Failed to get route_id for {source}->{destination}")
                continue

            # Store services and observations
            for svc_data in new_services:
                try:
                    svc_result = supabase.table('bus_services').upsert({
                        'route_id': route_id,
                        'operator_name': svc_data.get('operator', ''),
                        'service_identifier': svc_data.get('service_identifier', ''),
                        'bus_type': svc_data.get('bus_type', ''),
                        'departure_time': svc_data.get('departure_time', ''),
                        'arrival_time': svc_data.get('arrival_time', ''),
                        'boarding_point': svc_data.get('boarding_point', ''),
                        'dropping_point': svc_data.get('dropping_point', ''),
                    }, on_conflict='route_id,operator_name,service_identifier').execute()

                    if svc_result.data:
                        service_id = svc_result.data[0]['id']
                        total_services += 1

                        # Store observations for this service
                        for obs in new_observations:
                            obs_service_id = obs.get('bus_service_id', '')
                            if obs_service_id == svc_data.get('composite_id', ''):
                                supabase.table('fare_observations').upsert({
                                    'route_id': route_id,
                                    'bus_service_id': service_id,
                                    'fare': obs.get('fare', 0),
                                    'available_seats': obs.get('available_seats', 0),
                                    'rating': obs.get('rating'),
                                    'observed_at': obs.get('observed_at', datetime.utcnow().isoformat()),
                                    'apify_run_id': obs.get('apify_run_id', ''),
                                }, on_conflict='route_id,bus_service_id,observed_at').execute()
                                total_observations += 1

                except Exception as e:
                    logger.error(f"Error storing service: {e}")

        except Exception as e:
            logger.error(f"Error processing route {source}->{destination}: {e}")

    logger.info(f"Job completed. Total services: {total_services}, observations: {total_observations}")


if __name__ == "__main__":
    import os
    import time
    from datetime import datetime

    main()