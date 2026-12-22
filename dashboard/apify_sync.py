#!/usr/bin/env python3
"""
Synchronous wrapper for Apify client to fetch real-time bus fares
Can be called from Streamlit dashboard
"""

import os
import sys
import time
import json
import logging
from typing import Dict, List, Any, Optional
from datetime import datetime

# Add project root to path - works regardless of working directory
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Import with fallback for Streamlit Cloud
try:
    from app.scraper.apify_client import (
        ApifyClient, build_actor_input, parse_actor_output,
        check_budget_consumption, get_monthly_budget_inr
    )
    from app.scraper.data_mapper import map_apify_to_db_records
except ImportError:
    # Fallback for Streamlit Cloud - try alternative import paths
    try:
        sys.path.insert(0, os.path.join(PROJECT_ROOT, 'app'))
        from scraper.apify_client import (
            ApifyClient, build_actor_input, parse_actor_output,
            check_budget_consumption, get_monthly_budget_inr
        )
        from scraper.data_mapper import map_apify_to_db_records
    except ImportError as e:
        logging.error(f"Failed to import apify_client: {e}")
        raise

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Budget check
BUDGET_INR = int(os.getenv("MONTHLY_BUDGET_INR", "0"))  # 0 = unlimited


def fetch_fares_realtime(source: str, destination: str, journey_date: str,
                         country: str = "India", max_buses: int = 50) -> Dict[str, Any]:
    """
    Synchronous wrapper to fetch real-time fares from Apify.

    Args:
        source: Source city name
        destination: Destination city name
        journey_date: Journey date in YYYY-MM-DD format
        country: Country name (default: India)
        max_buses: Maximum buses to fetch

    Returns:
        Dict with 'success', 'services', 'observations', 'message', 'raw_data'
    """
    api_token = os.getenv("APIFY_TOKEN")
    if not api_token:
        return {
            "success": False,
            "services": [],
            "observations": [],
            "message": "APIFY_TOKEN not configured",
            "raw_items": []
        }

    # Check budget
    BUDGET_INR = int(os.getenv("MONTHLY_BUDGET_INR", "0"))
    if BUDGET_INR > 0:
        allowed, msg = check_budget_consumption(estimated_events=max_buses, monthly_budget_inr=BUDGET_INR)
        if not allowed:
            return {"success": False, "services": [], "observations": [], "message": f"Budget exceeded: {msg}", "raw_items": []}

    try:
        client = ApifyClient(api_token)

        # Step 1: Trigger the Actor
        input_data = build_actor_input(
            source=source,
            destination=destination,
            journey_date=journey_date,
            country=country,
            max_items=max_buses,
        )

        logger.info(f"Triggering Apify Actor for {source} -> {destination} on {journey_date}")
        response = client.trigger_actor(input_data=input_data)

        # Accept RUNNING, QUEUED, or READY as valid initial statuses
        if response.status not in ["RUNNING", "QUEUED", "READY"]:
            logger.error(f"Actor failed to start: status={response.status}, error={response.error}")
            return {
                "success": False,
                "services": [],
                "observations": [],
                "message": f"Actor failed to start: {response.error}",
                "raw_items": []
            }

        # Step 2: Poll for completion
        max_polls = 30  # ~5 minutes with 10s delay
        run_id = response.run_id
        dataset_id = response.dataset_id

        logger.info(f"Actor triggered: run_id={run_id}, initial_status={response.status}")

        for poll_num in range(30):
            time.sleep(10)
            run_status = client.get_run_status(run_id)

            # Handle different response structures
            data = run_status.get("data", run_status)
            status = data.get("status", "unknown")

            logger.info(f"Actor poll {poll_num + 1}: status={status}")

            if status in ["SUCCEEDED", "FAILED", "CANCELLED"]:
                break

        # Step 3: Get dataset if run succeeded
        if status != "SUCCEEDED" or not dataset_id:
            logger.error(f"Actor failed: status={status}, dataset_id={dataset_id}")
            return {
                "success": False,
                "services": [],
                "observations": [],
                "message": f"Actor failed: {status}",
                "raw_items": []
            }

        # Step 4: Get dataset items
        logger.info(f"Fetching dataset items from dataset_id={dataset_id}")
        items = client.get_dataset_items(dataset_id=dataset_id, limit=max_buses * 3)

        logger.info(f"Retrieved {len(items)} raw items from Apify")

        # Log first few items for debugging
        for i, item in enumerate(items[:3]):
            logger.info(f"Raw item {i}: keys={list(item.keys())}, sample={str(item)[:200]}")

        if not items:
            return {
                "success": True,
                "services": [],
                "observations": [],
                "message": "No data returned from Apify (no buses found for this route/date)",
                "raw_items": []
            }

        # Step 5: Parse and map to our schema
        records = parse_actor_output(items)

        logger.info(f"Parsed {len(records)} normalized records from Apify")

        # Log parsed records for debugging
        for i, rec in enumerate(records[:3]):
            logger.info(f"Parsed record {i}: operator={rec.operator}, fare={rec.fare}, seats={rec.available_seats}")

        # Map to database records
        temp_route_id = f"search_{datetime.now().strftime('%Y%m%d%H%M%S')}"
        new_services, new_observations, skipped = map_apify_to_db_records(records, "temp_route")

        logger.info(f"Mapped to {len(new_services)} services, {len(new_observations)} observations, {len(skipped)} skipped")

        # Convert to serializable format
        services_data = []
        for svc in new_services:
            services_data.append({
                "operator": svc.get("operator", ""),
                "service_identifier": svc.get("service_identifier", ""),
                "bus_type": svc.get("bus_type", ""),
                "departure_time": svc.get("departure_time", ""),
                "arrival_time": svc.get("arrival_time", ""),
                "boarding_point": svc.get("boarding_point", ""),
                "dropping_point": svc.get("dropping_point", ""),
            })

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
            "message": f"Fetched {len(services_data)} services, {len(observations_data)} observations",
            "raw_items": items,
            "parsed_records": [
                {
                    "operator": r.operator,
                    "fare": r.fare,
                    "seats": r.available_seats,
                    "bus_type": r.bus_type,
                    "departure": r.departure_time,
                    "arrival": r.arrival_time
                } for r in records
            ]
        }

    except Exception as e:
        logger.error(f"Error fetching from Apify: {e}", exc_info=True)
        return {
            "success": False,
            "services": [],
            "observations": [],
            "message": f"Error: {str(e)}",
            "raw_items": []
        }


def fetch_and_store_fares(source: str, destination: str, journey_date: str,
                          country: str = "India", max_buses: int = 50) -> Dict[str, Any]:
    """
    Fetch fares from Apify AND store in Supabase.
    Returns summary of what was stored.
    """
    from app.database.supabase_client import (
        MonitoredRoutesRepository, BusServicesRepository, FareObservationsRepository
    )

    # First check if route exists in monitored routes
    routes_repo = MonitoredRoutesRepository()
    route = None

    routes = routes_repo.list_active()
    for r in routes:
        if (r.get('source', '').lower() == source.lower() and
            r.get('destination', '').lower() == destination.lower() and
            r.get('journey_date') == journey_date):
            route = r
            break

    if not route:
        # Auto-add route
        route_data = routes_repo.upsert(
            source=source, destination=destination,
            journey_date=journey_date, country="India", is_active=True
        )
        if route_data:
            route = route_data
        else:
            return {"success": False, "message": "Failed to create route"}

    route_id = route.get('id')

    # Fetch from Apify
    result = fetch_fares_realtime(source, destination, journey_date, max_buses=50)

    if not result["success"]:
        return result

    # Store in database
    bus_services_repo = BusServicesRepository()
    fare_repo = FareObservationsRepository()

    stored_services = 0
    stored_observations = 0

    # Store services and observations
    for svc_data in result["services"]:
        try:
            svc_result = bus_services_repo.upsert_service(
                route_id=route_id,
                operator=svc_data["operator"],
                service_identifier=svc_data["service_identifier"],
                bus_type=svc_data["bus_type"],
                departure_time=svc_data["departure_time"],
                arrival_time=svc_data["arrival_time"],
                boarding_point=svc_data["boarding_point"],
                dropping_point=svc_data["dropping_point"],
            )
            if svc_result:
                stored_services += 1

                # Store observations for this service
                for obs in result["observations"]:
                    if obs["bus_service_id"] == svc_result.get("composite_id", ""):
                        fare_repo.insert_observation(
                            route_id=route_id,
                            bus_service_id=obs["bus_service_id"],
                            fare=obs["fare"],
                            available_seats=obs["available_seats"],
                            rating=obs["rating"],
                            observed_at=obs["observed_at"],
                            apify_run_id=obs["apify_run_id"]
                        )
                        stored_observations += 1
        except Exception as e:
            logger.error(f"Error storing service: {e}")

    return {
        "success": True,
        "message": f"Stored {stored_services} services, {stored_observations} observations",
        "services_stored": stored_services,
        "observations_stored": stored_observations,
        "route_id": route_id
    }