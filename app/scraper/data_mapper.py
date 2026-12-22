"""
Data Mapper Module for Farelytics

Maps between Apify Actor output format and Supabase database schema.
Handles:
- Field name normalization and alias resolution
- Duplicate detection and prevention
- Composite identifier generation when stable IDs are unavailable
- Validation of extracted fields
- Safe insertion preparation
"""

import re
import hashlib
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime

from config import LOG_LEVEL

logger = logging.getLogger(__name__)


# ===== FIELD ALIAS MAPS =====

# Apify Actor may use various field names for the same data point
FIELD_ALIASES = {
    "source": ["from", "origin", "start_city"],
    "destination": ["to", "dest", "end_city"],
    "journey_date": ["dateOfJourney", "journeyDate", "date", "travelDate"],
    "operator": ["operator", "busName", "travelsName", "transportName", "carrier"],
    "service_identifier": [
        "serviceIdentifier",
        "service",
        "busNumber",
        "bus_service",
        "routeNumber",
    ],
    "departure_time": [
        "departureTime",
        "departure",
        "startTime",
        "leaveTime",
    ],
    "arrival_time": ["arrivalTime", "arrival", "endTime", "reachTime"],
    "journey_duration_min": [
        "journeyDurationMin",
        "duration",
        "travelDurationMin",
        "durationMin",
    ],
    "fare": ["fare", "price", "ticketPrice", "cost", "ticketCost"],
    "fare_range": ["fareRange", "priceRange", "price_range"],
    "available_seats": ["availableSeats", "seats", "seatsAvailable"],
    "bus_type": ["busType", "bus_type", "type", "vehicleType"],
    "rating": ["rating", "ratingScore", "ratingValue", "stars"],
    "boarding_points": ["boardingPoints", "boarding_points", "boardingPointsList"],
    "dropping_points": ["droppingPoints", "dropping_points", "droppingPointsList"],
}


def normalize_key(key: str) -> str:
    """Normalize a dictionary key for alias matching."""
    return key.lower().replace("_", "").replace("-", "")


def get_value_with_aliases(
    item: Dict[str, Any], aliases: List[str], default: Any = ""
) -> Any:
    """
    Extract a value from a dict using a list of possible field names (aliases).

    Args:
        item: The dictionary to search
        aliases: List of possible key names
        default: Default value if none found

    Returns:
        The found value or default
    """
    normalized = normalize_key(key) if aliases else ""

    # First try exact matches
    for alias in aliases:
        if alias in item:
            return item[alias]

    # Then try normalized key matching
    for alias in aliases:
        norm_alias = normalize_key(alias)
        for key, value in item.items():
            if normalize_key(key) == norm_alias and value is not None:
                return value

    return default


def extract_bus_record(item: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extract and normalize a bus record from raw Apify Actor output.

    Uses FIELD_ALIASES to handle varying field names across different
    Actor versions or data sources.

    Args:
        item: Raw JSON item from Apify Dataset

    Returns:
        Dict with normalized field names
    """
    record = {}

    for standard_name, aliases in FIELD_ALIASES.items():
        record[standard_name] = get_value_with_aliases(item, aliases, default="")

    # Ensure journey_date is in YYYY-MM-DD format
    if record.get("journey_date"):
        # Try to normalize date formats
        date_val = record["journey_date"]
        # Common patterns: "2026-12-25", "25-12-2026", "25/12/2026"
        normalized = normalize_journey_date(date_val)
        record["journey_date"] = normalized or ""

    # Ensure fare is a valid float
    if record.get("fare") is not None:
        try:
            record["fare"] = float(record["fare"])
        except (ValueError, TypeError):
            record["fare"] = 0.0

    # Ensure available_seats is a valid int
    if record.get("available_seats") is not None:
        try:
            record["available_seats"] = int(record["available_seats"])
        except (ValueError, TypeError):
            record["available_seats"] = 0

    # Ensure journey_duration_min is a valid int
    if record.get("journey_duration_min") is not None:
        try:
            record["journey_duration_min"] = int(record["journey_duration_min"])
        except (ValueError, TypeError):
            record["journey_duration_min"] = 0

    logger.debug(f"Extracted normalized record: {record}")
    return record


def normalize_journey_date(date_str: str) -> Optional[str]:
    """
    Normalize journey date to YYYY-MM-DD format.

    Handles various date formats that Apify might return.
    """
    if not date_str:
        return None

    try:
        # Already YYYY-MM-DD
        if re.match(r"^\d{4}-\d{2}-\d{2}$", str(date_str)):
            return str(date_str)

        # DD-MM-YYYY
        match = re.match(r"^(\d{2})-(\d{2})-(\d{4})$", str(date_str))
        if match:
            day, month, year = match.groups()
            # Validate reasonable date
            if 1 <= int(day) <= 31 and 1 <= int(month) <= 12:
                return f"{year}-{month}-{day}"

        # MM/DD/YYYY or DD/MM/YYYY ambiguity - try both
        # Assume Indian format DD/MM/YYYY for consistency
        match = re.match(r"^(\d{2})/(\d{2})/(\d{4})$", str(date_str))
        if match:
            day, month, year = match.groups()
            if 1 <= int(day) <= 31 and 1 <= int(month) <= 12:
                return f"{year}-{month}-{day}"

        # YYYY/MM/DD
        match = re.match(r"^(\d{4})/(\d{2})/(\d{2})$", str(date_str))
        if match:
            year, month, day = match.groups()
            return f"{year}-{month}-{day}"

        # Try Python dateutil as fallback
        from dateutil import parser
        try:
            parsed = parser.parse(str(date_str), dayfirst=False)
            return parsed.strftime("%Y-%m-%d")
        except Exception:
            pass

        logger.warning(f"Could not normalize date: {date_str}")
        return None

    return None


# ===== DUPLICATE DETECTION =====


def generate_composite_id(
    operator: str,
    departure_time: str,
    bus_type: str,
    boarding_point: str,
    dropping_point: str,
) -> str:
    """
    Generate a composite identifier for a bus service when no stable ID exists.

    Composite is based on: operator + departure_time + bus_type + boarding + dropping
    Hashing ensures consistent IDs even if input order varies.

    Args:
        operator: Bus operator name
        departure_time: Departure time string
        bus_type: Type of bus (AC, Sleeper, etc.)
        boarding_point: Boarding point location
        dropping_point: Dropping point location

    Returns:
        Unique hash-based identifier string
    """
    # Normalize all components for consistent hashing
    components = [
        (operator or "").strip().lower(),
        (departure_time or "").strip().lower(),
        (bus_type or "").strip().lower(),
        (boarding_point or "").strip().lower(),
        (dropping_point or "").strip().lower(),
    ]

    # Create a deterministic hash
    hash_input = "|".join(components)
    hash_value = hashlib.md5(hash_input.encode("utf-8")).hexdigest()[:12]

    # Format: OP-DEPARTURE-BUS-TYPE-BOARDING-DROPPING-hash
    # But we'll just use the hash for simplicity and add a prefix
    return f"bus_{hash_value}"


def is_duplicate_service(
    record: Dict[str, Any],
    existing_services: List[Dict[str, Any]],
    tolerance_minutes: int = 30,
) -> bool:
    """
    Check if a bus service record is a duplicate of existing services.

    Uses composite ID matching with time tolerance for departures.

    Args:
        record: Normalized bus record
        existing_services: List of existing service records from DB
        tolerance_minutes: Time window (minutes) to consider departures as same

    Returns:
        True if this is a duplicate service
    """
    # Generate composite ID for the new record
    new_id = generate_composite_id(
        operator=record.get("operator", ""),
        departure_time=record.get("departure_time", ""),
        bus_type=record.get("bus_type", ""),
        boarding_point=record.get("boarding_points", [""])[0] if record.get("boarding_points") else "",
        dropping_point=record.get("dropping_points", [""])[0] if record.get("dropping_points") else "",
    )

    # Check against existing
    for existing in existing_services:
        existing_id = existing.get("composite_id", "")
        if existing_id == new_id:
            return True

        # Additional check: same operator + similar departure time
        if (
            existing.get("operator", "").lower() == record.get("operator", "").lower()
            and existing.get("departure_time")
        ):
            # Simple string comparison for departure times
            if existing.get("departure_time") == record.get("departure_time"):
                return True

    return False


# ===== TREND AND ANALYSIS HELPERS =====


def calculate_percentage_change(
    current: float, previous: float
) -> Tuple[float, str]:
    """
    Calculate percentage change between two fare values.

    Returns:
        Tuple of (percentage_change, direction)
        - percentage_change: float (positive = increase, negative = decrease)
        - direction: "increase", "decrease", or "stable"
    """
    if previous == 0:
        if current > 0:
            return 100.0, "increase"  # New price, was free/none before
        return 0.0, "stable"

    change = ((current - previous) / previous) * 100

    if change > 5:
        direction = "increase"
    elif change < -5:
        direction = "decrease"
    else:
        direction = "stable"

    return round(change, 2), direction


def calculate_statistics(
    fares: List[float]
) -> Dict[str, float]:
    """
    Calculate statistics from a list of fare observations.

    Returns dict with: count, min, max, mean, median, std_dev
    """
    if not fares:
        return {"count": 0, "min": 0, "max": 0, "mean": 0, "median": 0, "std_dev": 0}

    import statistics

    sorted_fares = sorted(fares)
    count = len(fares)
    min_fare = min(fares)
    max_fare = max(fares)
    mean_fare = sum(fares) / count

    # Median
    if count % 2 == 0:
        median = (sorted_fares[count // 2 - 1] + sorted_fares[count // 2]) / 2
    else:
        median = sorted_fares[count // 2]

    # Standard deviation
    if count > 1:
        std_dev = statistics.stdev(fares) if count > 2 else 0
    else:
        std_dev = 0

    return {
        "count": float(count),
        "min": float(min_fare),
        "max": float(max_fare),
        "mean": float(mean_fare),
        "median": float(median),
        "std_dev": float(std_dev),
    }


# ===== MAIN MAPPING FUNCTION =====


def map_apify_to_db_records(
    apify_records: List[Dict[str, Any]],
    route_id: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Map Apify Actor output records to database insertion structures.

    Separates into three categories:
    1. New services to insert
    2. New fare observations to insert
    3. Records that are duplicates/skipped

    Args:
        apify_records: List of normalized ApifyBusRecord dicts
        route_id: The route identifier (source-destination-journey_date composite)

    Returns:
        Tuple of (new_services, new_observations, skipped_records)
    """
    new_services = []
    new_observations = []
    skipped_records = []

    # Track which services we've already identified for this route
    seen_service_ids = set()

    for i, record in enumerate(apify_records):
        try:
            # Generate composite ID for duplicate detection
            composite_id = generate_composite_id(
                operator=record.get("operator", ""),
                departure_time=record.get("departure_time", ""),
                bus_type=record.get("bus_type", ""),
                boarding_point=record.get("boarding_points", [""])[0]
                if record.get("boarding_points")
                else "",
                dropping_point=record.get("dropping_points", [""])[0]
                if record.get("dropping_points")
                else "",
            )

            # Check for duplicates within this run
            if composite_id in seen_service_ids:
                logger.warning(
                    f"Record {i} has duplicate composite_id within run: {composite_id}"
                )
                skipped_records.append(
                    {"reason": "duplicate_within_run", "record": record}
                )
                continue

            seen_service_ids.add(composite_id)

            # Validate required fields
            if not record.get("source") or not record.get("destination"):
                skipped_records.append(
                    {"reason": "missing_route_info", "record": record}
                )
                continue

            if record.get("fare", 0) <= 0:
                logger.warning(f"Record {i} has non-positive fare, setting observation only")
                # Still insert as observation but mark service as unknown
                service_info = {
                    "route_id": route_id,
                    "operator": record.get("operator", "Unknown"),
                    "service_identifier": record.get("service_identifier", ""),
                    "bus_type": record.get("bus_type", ""),
                    "departure_time": record.get("departure_time", ""),
                    "arrival_time": record.get("arrival_time", ""),
                    "boarding_point": record.get("boarding_points", [""])[0]
                    if record.get("boarding_points")
                    else "",
                    "dropping_point": record.get("dropping_points", [""])[0]
                    if record.get("dropping_points")
                    else "",
                }
                new_services.append(service_info)

                observation = {
                    "route_id": route_id,
                    "bus_service_id": composite_id,
                    "fare": record.get("fare", 0),
                    "available_seats": record.get("available_seats", 0),
                    "rating": record.get("rating"),
                    "observed_at": datetime.utcnow().isoformat(),
                    "apify_run_id": "",
                }
                new_observations.append(observation)
                continue

            # Build service record (insert if new)
            service_info = {
                "route_id": route_id,
                "operator": record.get("operator", "Unknown"),
                "service_identifier": record.get("service_identifier", ""),
                "bus_type": record.get("bus_type", ""),
                "departure_time": record.get("departure_time", ""),
                "arrival_time": record.get("arrival_time", ""),
                "boarding_point": record.get("boarding_points", [""])[0]
                if record.get("boarding_points")
                else "",
                "dropping_point": record.get("dropping_points", [""])[0]
                if record.get("dropping_points")
                else "",
            }
            new_services.append(service_info)

            # Build fare observation record
            observation = {
                "route_id": route_id,
                "bus_service_id": composite_id,
                "fare": record.get("fare", 0),
                "available_seats": record.get("available_seats", 0),
                "rating": record.get("rating"),
                "observed_at": datetime.utcnow().isoformat(),
                "apify_run_id": record.get("journey_date", ""),
            }
            new_observations.append(observation)

        except Exception as e:
            logger.error(f"Failed to map record {i}: {e}")
            skipped_records.append({"reason": "mapping_error", "record": record, "error": str(e)})

    logger.info(
        f"Mapping complete: {len(new_services)} services, "
        f"{len(new_observations)} observations, "
        f"{len(skipped_records)} skipped"
    )

    return new_services, new_observations, skipped_records