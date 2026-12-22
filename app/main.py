"""
Main Orchestration Module for Farelytics

The central entry point that coordinates all components:
- Apify data collection
- Database storage
- Fare analysis
- Recommendation engine
- Email notifications
- Scheduling and quota management

This module follows the modular architecture design, with each concern
handled by its dedicated sub-module.
"""

import asyncio
import logging
import os
import sys
import time
from typing import Dict, List, Any, Optional

from config import (
    DEFAULT_ROUTES,
    get_default_routes,
    LOGGING,
)
from app.database.supabase_client import init_database_tables, check_connection as check_db_connection
from app.scraper.apify_client import fetch_fares_from_apify
from app.database.supabase_client import (
    MonitoredRoutesRepository,
    BusServicesRepository,
    FareObservationsRepository,
    RecommendationsRepository,
    NotificationLogsRepository,
    init_database_tables as init_tables,
    check_connection as check_db_connection,
)
from app.analyzer.fare_analyzer import analyze_route_fares
from app.recommendation.decision_engine import FareRecommendationEngine
from app.notifications.email_service import GmailSMTPClient, NotificationService

# Get LOG_LEVEL from environment
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# Configure logging
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format=LOGGING.get("format", "%(asctime)s - %(name)s - %(levelname)s - %(message)s"),
    handlers=[
        logging.StreamHandler(sys.stdout),
    ],
)

logger = logging.getLogger(__name__)

# Module-level singletons
_recommendation_engine = None
_notification_service = None
_smtp_client = None


def run_fare_monitoring_cycle() -> Dict[str, Any]:
    """
    Execute one complete fare monitoring cycle.

    This is the main orchestration function that:
    1. Loads monitored routes from database
    2. For each route, triggers Apify Actor
    3. Parses and stores the data
    4. Analyzes fare trends
    5. Generates recommendations
    6. Sends email alerts when appropriate
    7. Logs execution status

    Returns:
        Dict with execution summary and statistics
    """
    start_time = time.time()
    logger.info("=" * 60)
    logger.info("Starting Farelytics monitoring cycle")
    logger.info("=" * 60)

    execution_summary = {
        "start_time": start_time,
        "routes_processed": 0,
        "buses_fetched": 0,
        "observations_stored": 0,
        "recommendations_generated": 0,
        "emails_sent": 0,
        "errors": [],
        "status": "success",
    }

    try:
        # Step 1: Initialize database connections and ensure tables exist
        logger.info("Initializing database connection...")
        if not check_db_connection():
            raise Exception("Failed to connect to Supabase database")

        # Initialize tables if needed (in practice, Supabase handles this via migrations)
        init_tables()
        logger.info("Database initialization complete")

        # Step 2: Load monitored routes
        routes_repo = MonitoredRoutesRepository()
        active_routes = routes_repo.list_active()
        logger.info(f"Found {len(active_routes)} active monitored routes")

        # Also include default routes if none configured
        if not active_routes:
            logger.warning("No active routes in database, using defaults")
            default_routes = get_default_routes()
            for route_data in default_routes:
                routes_repo.upsert(
                    source=route_data["source"],
                    destination=route_data["destination"],
                    journey_date=route_data["journey_date"],
                    country=route_data.get("country", "India"),
                    is_active=True,
                )
            active_routes = routes_repo.list_active()

        # Step 3: Process each route
        fare_repo = FareObservationsRepository()
        bus_services_repo = BusServicesRepository()
        rec_engine = get_recommendation_engine()
        notif_service = get_notification_service()

        for route in active_routes:
            try:
                route_id = route.get("id", "")
                source = route.get("source", "")
                destination = route.get("destination", "")
                journey_date = route.get("journey_date", "")
                country = route.get("country", "India")

                logger.info(
                    f"Processing route: {source} -> {destination} on {journey_date}"
                )

                execution_summary["routes_processed"] += 1

                # Check budget before triggering Apify
                from config import is_budget_unlimited, get_monthly_budget_inr
                if not is_budget_unlimited():
                    budget = get_monthly_budget_inr()
                    logger.info(
                        f"Budget check: ₹{budget} monthly limit (0=unlimited) - proceeding with quota awareness"
                    )

                # Step 3a: Fetch data from Apify
                # Get API token from environment (set by GitHub Actions or local .env)
                apify_token = os.getenv("APIFY_TOKEN", "")

                if not apify_token:
                    error_msg = "APIFY_TOKEN not configured - skipping Apify fetch"
                    logger.warning(error_msg)
                    execution_summary["errors"].append(error_msg)
                    continue

                # Fetch fares from Apify (run async function in event loop)
                try:
                    apify_result = asyncio.run(
                        fetch_fares_from_apify(
                            token=apify_token,
                            source=source,
                            destination=destination,
                            journey_date=journey_date,
                            country=country,
                            max_buses=50,  # Configurable limit
                        )
                    )
                except Exception as e:
                    logger.error(f"Apify fetch failed: {e}")
                    apify_result = {"records": [], "status": "error", "consumption_warning": str(e)}

                # Check for consumption warning
                if apify_result.get("consumption_warning"):
                    logger.warning(apify_result["consumption_warning"])

                # Check if Actor run succeeded
                if apify_result.get("status") != "SUCCEEDED" and apify_result.get("status") != "RUNNING":
                    error_msg = (
                        f"Apify Actor failed: {apify_result.get('status')} - "
                        f"{apify_result.get('consumption_warning', '')}"
                    )
                    logger.warning(error_msg)
                    execution_summary["errors"].append(error_msg)
                    # Still store historical data if available from previous runs
                    continue

                # Step 3b: Parse and normalize the output
                raw_records = apify_result.get("records", [])
                logger.info(f"Received {len(raw_records)} raw records from Apify")

                # Parse using data mapper
                from app.scraper.data_mapper import map_apify_to_db_records

                new_services, new_observations, skipped_records = (
                    map_apify_to_db_records(raw_records, route_id)
                )

                logger.info(
                    f"Mapping complete: {len(new_services)} services, "
                    f"{len(new_observations)} observations, "
                    f"{len(skipped_records)} skipped"
                )

                # Step 3c: Store new services in database
                for service in new_services:
                    try:
                        result = bus_services_repo.upsert_service(
                            route_id=route_id,
                            operator=service.get("operator", "Unknown"),
                            service_identifier=service.get("service_identifier", ""),
                            bus_type=service.get("bus_type", ""),
                            departure_time=service.get("departure_time", ""),
                            arrival_time=service.get("arrival_time", ""),
                            boarding_point=service.get("boarding_point", ""),
                            dropping_point=service.get("dropping_point", ""),
                        )
                        if result:
                            logger.debug(
                                f"Service stored: {result.get('service_identifier', 'unknown')}"
                            )
                    except Exception as e:
                        logger.error(f"Failed to store service: {e}")
                        execution_summary["errors"].append(f"Service storage error: {e}")

                # Step 3d: Store new fare observations
                for observation in new_observations:
                    try:
                        result = fare_repo.insert_observation(
                            route_id=route.get("id", ""),
                            bus_service_id=observation.get("bus_service_id", ""),
                            fare=observation.get("fare", 0),
                            available_seats=observation.get("available_seats", 0),
                            rating=observation.get("rating"),
                            observed_at=observation.get("observed_at", ""),
                            apify_run_id=observation.get("apify_run_id", ""),
                        )
                        if result and result.get("skipped") != True:
                            execution_summary["observations_stored"] += 1
                        elif result and result.get("reason") == "duplicate_recent_notification":
                            # Not an error, just a skip
                            pass
                        else:
                            logger.warning(
                                f"Observation skipped (possibly duplicate): {observation}"
                            )
                    except Exception as e:
                        logger.error(f"Failed to store observation: {e}")
                        execution_summary["errors"].append(f"Observation storage error: {e}")

                # Step 4: Analyze fare trends
                try:
                    analysis = analyze_route_fares(
                        route_id=route.get("id", ""),
                        observations_repository=fare_repo,
                        min_observations=3,
                    )

                    # Step 5: Generate recommendation
                    # Get recent observations for recommendation
                    services = bus_services_repo.get_by_route(route.get("id", ""))
                    recent_observations = []
                    if services:
                        first_service = services[0]
                        composite_id = first_service.get("composite_id", "")
                        if composite_id:
                            recent_observations = fare_repo.get_observations_by_service(composite_id)

                    # Simplify: just pass route_id and let engine get its own data
                    recommendation = rec_engine.generate_recommendation(
                        route_id=route.get("id", ""),
                        analysis=analysis,
                        observations=recent_observations,
                    )

                    # Store the recommendation
                    rec_repo = RecommendationsRepository()
                    rec_result = rec_repo.upsert_recommendation(
                        bus_service_id=recommendation.get("route_id", route.get("id", "")),
                        current_fare=recommendation.get("current_fare", 0),
                        recommendation=recommendation.get("recommendation", "MONITOR"),
                        reason=recommendation.get("reason", ""),
                        confidence=recommendation.get("confidence", 0),
                    )

                    if rec_result:
                        execution_summary["recommendations_generated"] += 1
                        logger.info(
                            f"Recommendation generated: "
                            f"{recommendation.get('recommendation')} "
                            f"(confidence: {recommendation.get('confidence')}%)"
                        )

                    # Step 6: Send email notifications if needed
                    # Check if we should send an alert
                    if recommendation.get("recommendation") in ["BOOK NOW", "WAIT"]:
                        # Check for fare change significance
                        pct_change = abs(
                            recommendation.get("percentage_change", 0)
                        )

                        # Only send email for significant changes (>10%)
                        if pct_change >= 10:
                            # Get the operator and service info from recent observations
                            obs_list = fare_repo.get_observations_by_service(
                                recommendation.get("route_id", route.get("id", ""))
                            )

                            if obs_list:
                                # Get the most recent observation
                                latest_obs = obs_list[0]
                                current_fare = latest_obs.get("fare", 0)
                                previous_obs = obs_list[1] if len(obs_list) > 1 else latest_obs
                                previous_fare = previous_obs.get("fare", current_fare)

                                # Get operator from bus services
                                service_list = bus_services_repo.get_by_route(
                                    route.get("id", "")
                                )
                                operator = service_list[0].get(
                                    "operator_name", "Unknown"
                                ) if service_list else "Unknown"

                                # Determine notification type
                                if current_fare < previous_fare:
                                    # Fare decreased - send fare decrease alert
                                    notification_type = "fare_decrease"
                                    send_result = notif_service.send_fare_decrease_alert(
                                        bus_service_id=recommendation.get(
                                            "route_id", route.get("id", "")
                                        ),
                                        source=source,
                                        dest=destination,
                                        journey_date=journey_date,
                                        operator=operator,
                                        current_fare=current_fare,
                                        previous_fare=previous_fare,
                                        analysis=analysis,
                                    )
                                else:
                                    # Fare increased or significant change
                                    notification_type = "significant_increase"
                                    send_result = notif_service.send_significant_increase_alert(
                                        bus_service_id=recommendation.get(
                                            "route_id", route.get("id", "")
                                        ),
                                        source=source,
                                        dest=destination,
                                        journey_date=journey_date,
                                        operator=operator,
                                        current_fare=current_fare,
                                        previous_fare=previous_fare,
                                    )

                                if send_result.get("success"):
                                    execution_summary["emails_sent"] += 1

                except Exception as analysis_err:
                    logger.error(f"Analysis error for route {route_id}: {analysis_err}")
                    execution_summary["errors"].append(
                        f"Analysis error {route_id}: {str(analysis_err)}"
                    )

                # Small delay between routes to be kind to Apify
                time.sleep(1)

            except Exception as route_err:
                logger.error(
                    f"Error processing route {route.get('id', 'unknown')}: {route_err}"
                )
                execution_summary["errors"].append(
                    f"Route error {route.get('id', 'unknown')}: {str(route_err)}"
                )

        # Step 7: Log execution status
        execution_time = time.time() - start_time
        logger.info(
            f"Monitoring cycle complete in {execution_time:.1f}s"
        )
        logger.info(
            f"Summary: {execution_summary['routes_processed']} routes, "
            f"{execution_summary['observations_stored']} observations, "
            f"{execution_summary['recommendations_generated']} recommendations, "
            f"{execution_summary['emails_sent']} emails"
        )

        # Update summary status
        if execution_summary["errors"]:
            execution_summary["status"] = "completed_with_errors"
        else:
            execution_summary["status"] = "success"

    except Exception as main_err:
        logger.error(f"Critical error in monitoring cycle: {main_err}")
        execution_summary["status"] = "failed"
        execution_summary["errors"].append(f"Critical error: {str(main_err)}")

    return execution_summary


def get_recommendation_engine() -> FareRecommendationEngine:
    """Get or create the recommendation engine instance."""
    global _recommendation_engine
    if _recommendation_engine is None:
        _recommendation_engine = FareRecommendationEngine()
    return _recommendation_engine


def get_notification_service() -> NotificationService:
    """Get or create the notification service instance."""
    global _notification_service
    if _notification_service is None:
        _notification_service = NotificationService()
    return _notification_service


def get_smtp_client() -> GmailSMTPClient:
    """Get or create the SMTP client instance."""
    global _smtp_client
    if _smtp_client is None:
        _smtp_client = GmailSMTPClient()
    return _smtp_client


async def main() -> None:
    """
    Async entry point for the Farelytics agent.

    Can be run directly for testing or called from GitHub Actions.
    Executes one monitoring cycle then exits.
    """
    logger.info("Farelytics Bus Fare Agent starting...")

    # Execute one monitoring cycle
    summary = await run_fare_monitoring_cycle()

    # Print summary to console
    print("\n" + "=" * 60)
    print("FARELYtics MONITORING CYCLE SUMMARY")
    print("=" * 60)
    print(f"Status: {summary['status'].upper()}")
    print(f"Routes processed: {summary['routes_processed']}")
    print(f"Observations stored: {summary['observations_stored']}")
    print(f"Recommendations generated: {summary['recommendations_generated']}")
    print(f"Emails sent: {summary['emails_sent']}")
    if summary["errors"]:
        print(f"\nErrors ({len(summary['errors'])}):")
        for error in summary["errors"][:5]:  # Show first 5 errors
            print(f"  - {error}")
    print("=" * 60 + "\n")

    # Return appropriate exit code
    if summary["status"] in ["failed", "error"]:
        sys.exit(1)
    else:
        sys.exit(0)


if __name__ == "__main__":
    asyncio.run(main())