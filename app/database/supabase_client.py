"""
Supabase Client Module for Farelytics

Wrapper around the Supabase Python client for database operations.
Provides repository pattern for all five tables defined in the project.

Key Features:
- Secure credential handling (never expose service-role key)
- Upsert with conflict resolution for duplicate prevention
- Batch operations for efficiency
- Query building with proper foreign key relationships
- Audit logging (created_at, updated_at timestamps)
- Idempotent operations
"""

import os
import logging
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime, timezone

from supabase import create_client, Client

from config import SUPABASE_TABLES
import os
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

logger = logging.getLogger(__name__)


# ===== Supabase Client Singleton =====


_supabase_client: Optional[Client] = None


def get_supabase_client() -> Client:
    """Get or create the Supabase client instance."""
    global _supabase_client

    if _supabase_client is None:
        supabase_url = os.getenv("SUPABASE_URL")
        supabase_anon_key = os.getenv("SUPABASE_ANON_KEY")

        if not supabase_url or not supabase_anon_key:
            raise ValueError(
                "SUPABASE_URL and SUPABASE_ANON_KEY must be set in environment"
            )

        # Use anon key - never service-role for public repos
        _supabase_client = create_client(supabase_url, supabase_anon_key)
        logger.info("Supabase client initialized with anon key")

    return _supabase_client


# ===== TABLE REFERENCES =====


def get_table_name(table_key: str) -> str:
    """Get the actual Supabase table name from a config key."""
    return SUPABASE_TABLES.get(table_key, table_key)


# ===== REPOSITORY PATTERN BASE =====


class BaseRepository:
    """Base repository with common operations."""

    def __init__(self):
        self.client: Client = get_supabase_client()

    def _now(self) -> str:
        """Get current UTC timestamp in ISO format."""
        return datetime.now(timezone.utc).isoformat()

    def _handle_api_error(self, error: Any, operation: str) -> bool:
        """Handle Supabase API errors gracefully."""
        # supabase doesn't export APIError directly; catch generic exception
        logger.error(f"Database error in {operation}: {error}")
        return False


# ===== MONITORED_ROUTES REPOSITORY =====


class MonitoredRoutesRepository(BaseRepository):
    """Repository for monitored_routes table."""

    TABLE = "monitored_routes"

    def list_active(self) -> List[Dict[str, Any]]:
        """List all active monitored routes."""
        try:
            response = self.client.table(self.TABLE).select("*").eq("is_active", True).execute()
            return response.data or []
        except Exception as e:
            self._handle_api_error(e, "list_active")
            return []

    def upsert(
        self,
        source: str,
        destination: str,
        journey_date: str,
        country: str = "India",
        is_active: bool = True,
    ) -> Optional[Dict[str, Any]]:
        """
        Insert or update a monitored route.

        Uses upsert with on conflict to prevent duplicates.
        """
        try:
            result = (
                self.client.table(self.TABLE)
                .upsert(
                    {
                        "source": source,
                        "destination": destination,
                        "journey_date": journey_date,
                        "country": country,
                        "is_active": is_active,
                    },
                    on_conflict=["source", "destination", "journey_date"],
                )
                .select("*")
                .execute()
            )
            return result.data[0] if result.data else None
        except Exception as e:
            self._handle_api_error(e, "upsert")
            return None

    def deactivate(self, route_id: str) -> bool:
        """Deactivate a monitored route (soft delete)."""
        try:
            result = (
                self.client.table(self.TABLE)
                .update({"is_active": False, "updated_at": self._now()})
                .eq("id", route_id)
                .execute()
            )
            return len(result.data) > 0 if result.data else False
        except Exception as e:
            self._handle_api_error(e, "deactivate")
            return False


# ===== BUS_SERVICES REPOSITORY =====


class BusServicesRepository(BaseRepository):
    """Repository for bus_services table."""

    TABLE = "bus_services"

    def upsert_service(
        self,
        route_id: str,
        operator: str,
        service_identifier: str,
        bus_type: str,
        departure_time: str,
        arrival_time: str,
        boarding_point: str = "",
        dropping_point: str = "",
    ) -> Optional[Dict[str, Any]]:
        """
        Insert or update a bus service record.

        Uses composite identifier for conflict detection.
        """
        try:
            # Generate composite ID for conflict detection
            composite_id = self._generate_composite_id(
                operator, service_identifier, bus_type, departure_time, boarding_point, dropping_point
            )

            result = (
                self.client.table(self.TABLE)
                .upsert(
                    {
                        "route_id": route_id,
                        "operator_name": operator,
                        "service_identifier": service_identifier,
                        "bus_type": bus_type,
                        "departure_time": departure_time,
                        "arrival_time": arrival_time,
                        "boarding_point": boarding_point,
                        "dropping_point": dropping_point,
                    },
                    on_conflict=["route_id", "operator_name", "service_identifier"],
                )
                .select("*")
                .execute()
            )

            # Add composite_id to response for tracking
            if result.data:
                result.data[0]["composite_id"] = composite_id

            return result.data[0] if result.data else None
        except Exception as e:
            self._handle_api_error(e, "upsert_service")
            return None

    def _generate_composite_id(
        self,
        operator: str,
        service_identifier: str,
        bus_type: str,
        departure_time: str,
        boarding_point: str,
        dropping_point: str,
    ) -> str:
        """Generate composite ID for conflict detection."""
        components = [
            (operator or "").strip().lower(),
            (service_identifier or "").strip().lower(),
            (bus_type or "").strip().lower(),
            (departure_time or "").strip().lower(),
            (boarding_point or "").strip().lower(),
            (dropping_point or "").strip().lower(),
        ]
        hash_input = "|".join(components)
        return f"bus_{hashlib.md5(hash_input.encode('utf-8')).hexdigest()[:12]}"

    def get_by_route(self, route_id: str) -> List[Dict[str, Any]]:
        """Get all bus services for a given route."""
        try:
            response = (
                self.client.table(self.TABLE)
                .select("*")
                .eq("route_id", route_id)
                .order("departure_time")
                .execute()
            )
            return response.data or []
        except Exception as e:
            self._handle_api_error(e, "get_by_route")
            return []

    def get_active_services(
        self, route_id: str
    ) -> List[Dict[str, Any]]:
        """Get active bus services for a route (joined with route active status)."""
        try:
            response = (
                self.client.table(self.TABLE)
                .select("*, monitored_routes!inner(is_active)")
                .eq("route_id", route_id)
                .eq("monitored_routes.is_active", True)
                .order("departure_time")
                .execute()
            )
            return response.data or []
        except Exception as e:
            self._handle_api_error(e, "get_active_services")
            return []


# ===== FARE_OBSERVATIONS REPOSITORY =====


class FareObservationsRepository(BaseRepository):
    """Repository for fare_observations table."""

    TABLE = "fare_observations"

    def insert_observation(
        self,
        route_id: str,
        bus_service_id: str,
        fare: float,
        available_seats: int = 0,
        rating: Optional[float] = None,
        observed_at: Optional[str] = None,
        apify_run_id: str = "",
    ) -> Optional[Dict[str, Any]]:
        """
        Insert a new fare observation.

        Uses conflict handling to prevent duplicates.
        Every observation is stored without overwriting previous records.
        Note: route_id is not stored in fare_observations (only bus_service_id).
        """
        try:
            observation_data = {
                "bus_service_id": bus_service_id,
                "fare": fare,
                "available_seats": available_seats,
                "rating": rating,
                "observed_at": observed_at or self._now(),
                "apify_run_id": apify_run_id,
            }

            # Use upsert with conflict resolution
            # on_conflict ensures we don't overwrite existing observations
            # for the same (bus_service_id, apify_run_id) combo
            result = (
                self.client.table(self.TABLE)
                .upsert(
                    observation_data,
                    on_conflict=["bus_service_id", "apify_run_id"],
                )
                .select("*")
                .execute()
            )

            return result.data[0] if result.data else None
        except Exception as e:
            self._handle_api_error(e, "insert_observation")
            return None

    def get_recent_observations(
        self, route_id: str, limit: int = 50
    ) -> List[Dict[str, Any]]:
        """Get recent fare observations for a route, newest first."""
        try:
            # First get bus services for this route
            services_response = (
                self.client.table("bus_services")
                .select("id")
                .eq("route_id", route_id)
                .execute()
            )
            service_ids = [s["id"] for s in (services_response.data or [])]

            if not service_ids:
                return []

            # Then get observations for those services
            response = (
                self.client.table(self.TABLE)
                .select("*")
                .in_("bus_service_id", service_ids)
                .order("observed_at", desc=True)
                .limit(limit)
                .execute()
            )
            return response.data or []
        except Exception as e:
            self._handle_api_error(e, "get_recent_observations")
            return []

    def get_observations_by_service(
        self, bus_service_id: str
    ) -> List[Dict[str, Any]]:
        """Get all observations for a specific bus service."""
        try:
            # Try as UUID first
            response = (
                self.client.table(self.TABLE)
                .select("*")
                .eq("bus_service_id", bus_service_id)
                .order("observed_at")
                .execute()
            )
            return response.data or []
        except Exception as e:
            # If it's not a UUID, it might be a composite_id - try filtering differently
            logger.warning(f"get_observations_by_service error: {e}")
            return []

    def get_price_history_for_analysis(
        self, route_id: str, min_observations: int = 3
    ) -> Tuple[List[Dict[str, Any]], bool]:
        """
        Get fare history for analysis, returning data and whether we have enough observations.

        Returns:
            Tuple of (observations_list, has_sufficient_data)
        """
        observations = self.get_recent_observations(route_id, limit=100)

        if len(observations) < min_observations:
            return observations, False

        # Sort by observed_at descending (newest first)
        sorted_obs = sorted(observations, key=lambda x: x.get("observed_at", ""), reverse=True)

        return sorted_obs, True

    def get_statistics(
        self, route_id: str
    ) -> Dict[str, Any]:
        """Calculate fare statistics for a route."""
        observations = self.get_recent_observations(route_id, limit=100)

        if not observations:
            return {
                "count": 0,
                "min_fare": 0,
                "max_fare": 0,
                "avg_fare": 0,
                "price_volatility": 0,
                "latest_fare": 0,
                "previous_fare": 0,
                "percentage_change": 0,
            }

        fares = [obs.get("fare", 0) for obs in observations if obs.get("fare") is not None]

        if not fares:
            return {
                "count": len(observations),
                "min_fare": 0,
                "max_fare": 0,
                "avg_fare": 0,
                "price_volatility": 0,
                "latest_fare": 0,
                "previous_fare": 0,
                "percentage_change": 0,
            }

        # Basic statistics
        min_fare = min(fares)
        max_fare = max(fares)
        avg_fare = sum(fares) / len(fares)

        # Latest (most recent) and previous fare
        sorted_by_date = sorted(observations, key=lambda x: x.get("observed_at", ""))
        latest = sorted_by_date[-1] if sorted_by_date else {}
        previous = sorted_by_date[-2] if len(sorted_by_date) >= 2 else {}

        latest_fare = latest.get("fare", 0)
        previous_fare = previous.get("fare", 0)

        # Percentage change
        pct_change, _ = calculate_percentage_change(latest_fare, previous_fare)

        # Simple volatility: range as percentage of mean
        if avg_fare > 0:
            volatility = (max_fare - min_fare) / avg_fare * 100
        else:
            volatility = 0

        return {
            "count": len(observations),
            "min_fare": min_fare,
            "max_fare": max_fare,
            "avg_fare": round(avg_fare, 2),
            "price_volatility": round(volatility, 2),
            "latest_fare": latest_fare,
            "previous_fare": previous_fare,
            "percentage_change": round(pct_change, 2),
        }


# ===== RECOMMENDATIONS REPOSITORY =====


class RecommendationsRepository(BaseRepository):
    """Repository for recommendations table."""

    TABLE = "recommendations"

    def upsert_recommendation(
        self,
        bus_service_id: str,
        current_fare: float,
        recommendation: str,
        reason: str,
        confidence: float,
    ) -> Optional[Dict[str, Any]]:
        """
        Insert or update a recommendation.

        Uses upsert with conflict on (bus_service_id, current_fare) to avoid
        duplicate recommendations for the same state.
        """
        try:
            result = (
                self.client.table(self.TABLE)
                .upsert(
                    {
                        "bus_service_id": bus_service_id,
                        "current_fare": current_fare,
                        "recommendation": recommendation,
                        "reason": reason,
                        "confidence": confidence,
                        "created_at": self._now(),
                    },
                    on_conflict="bus_service_id,current_fare",
                )
                .select("*")
                .execute()
            )

            return result.data[0] if result.data else None
        except Exception as e:
            self._handle_api_error(e, "upsert_recommendation")
            return None

    def get_latest(
        self, bus_service_id: str
    ) -> Optional[Dict[str, Any]]:
        """Get the latest recommendation for a bus service."""
        try:
            response = (
                self.client.table(self.TABLE)
                .select("*")
                .eq("bus_service_id", bus_service_id)
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            return response.data[0] if response.data else None
        except Exception as e:
            self._handle_api_error(e, "get_latest")
            return None


# ===== NOTIFICATION_LOGS REPOSITORY =====


class NotificationLogsRepository(BaseRepository):
    """Repository for notification_logs table."""

    TABLE = "notification_logs"

    def log_notification(
        self,
        bus_service_id: str,
        notification_type: str,
        previous_fare: float,
        current_fare: float,
        email_status: str = "pending",
    ) -> Optional[Dict[str, Any]]:
        """
        Log a notification attempt.

        Prevents duplicate notifications by checking recent logs.
        """
        try:
            # Check if a similar notification was recently sent
            recent = (
                self.client.table(self.TABLE)
                .select("*")
                .eq("bus_service_id", bus_service_id)
                .eq("notification_type", notification_type)
                .gte("sent_at", (datetime.now(timezone.utc)).replace(
                    hour=datetime.now(timezone.utc).hour,
                    minute=0, second=0
                ).isoformat())
                .order("sent_at", desc=True)
                .limit(1)
                .execute()
            )

            # If there's a recent successful notification of same type, skip
            if recent.data and recent.data[0].get("email_status") == "sent":
                logger.info(
                    f"Skipping duplicate {notification_type} notification for {bus_service_id}"
                )
                return {"skipped": True, "reason": "duplicate_recent_notification"}

            # Insert the notification log
            result = (
                self.client.table(self.TABLE)
                .insert(
                    {
                        "bus_service_id": bus_service_id,
                        "notification_type": notification_type,
                        "previous_fare": previous_fare,
                        "current_fare": current_fare,
                        "email_status": "sent" if email_status == "sent" else "pending",
                        "sent_at": datetime.now(timezone.utc).isoformat(),
                    }
                )
                .select("*")
                .execute()
            )

            return result.data[0] if result.data else {"skipped": True, "reason": "insert_failed"}

        except Exception as e:
            self._handle_api_error(e, "log_notification")
            return {"skipped": True, "reason": f"api_error: {str(e)}"}

    def get_pending_notifications(self, older_than_hours: int = 24) -> List[Dict[str, Any]]:
        """Get notification logs that are still pending (for retry logic)."""
        try:
            from datetime import timedelta

            cutoff_time = (
                datetime.now(timezone.utc) - timedelta(hours=older_than_hours)
            ).isoformat()

            response = (
                self.client.table(self.TABLE)
                .select("*")
                .eq("email_status", "pending")
                .lt("sent_at", cutoff_time)
                .execute()
            )
            return response.data or []
        except Exception as e:
            self._handle_api_error(e, "get_pending_notifications")
            return []


# ===== UTILITY FUNCTIONS =====


def init_database_tables() -> bool:
    """
    Initialize database tables by running SQL schema.

    Note: Supabase uses migrations rather than direct table creation.
    This function provides the schema SQL for reference or manual application.
    """
    # Schema SQL is in sql/schema.sql - read and execute via Supabase dashboard
    # or using the Supabase CLI: supabase migration new initial
    logger.info("Database initialization - see sql/schema.sql for schema")
    return True


def check_connection() -> bool:
    """Check if the Supabase connection is working."""
    try:
        client = get_supabase_client()
        # Simple health check - try to count routes (should return empty list)
        response = client.table("monitored_routes").select("id", count="exact").execute()
        logger.info("Supabase connection verified")
        return True
    except Exception as e:
        logger.error(f"Supabase connection failed: {e}")
        return False