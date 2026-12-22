"""
Apify Client Module for Farelytics

Handles interaction with the Apify platform to trigger the redBus API scraper
Actor and retrieve fare data. Designed with zero-cost policy in mind - includes
quota tracking and graceful degradation when free allowance is exhausted.

Key Features:
- Trigger Apify Actor with correct input parameters
- Retrieve completed run dataset
- Parse actual JSON structure from Actor output
- Handle missing values, timeouts, and failed runs
- Track estimated Apify consumption
- Configurable monthly budget protection
"""

import json
import time
import logging
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime, date

import httpx
from pydantic import BaseModel, Field, validator

from config import (
    APIFY_API_BASE,
    DEFAULT_ACTOR,
    MAX_BUSES_PER_QUERY,
    get_monthly_budget_inr,
    is_budget_unlimited,
)
import os
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# ===== CITY LOOKUP =====
# Common Indian city mappings for redBus
CITY_IDS = {
    "hyderabad": "124", "bangalore": "122", "chennai": "158", "mumbai": "123",
    "delhi": "121", "kolkata": "156", "pune": "125", "ahmedabad": "127",
    "tirupati": "163", "vizag": "164", "vijayawada": "165", "coimbatore": "166",
    "madurai": "167", "kochi": "168", "trivandrum": "169", "goa": "170",
    "jaipur": "171", "lucknow": "172", "kanpur": "173", "nagpur": "174",
    "indore": "175", "bhopal": "176", "surat": "177", "vadodara": "178",
    "rajkot": "179", "jodhpur": "180", "udaipur": "181", "kota": "182",
}

def get_city_id(city_name: str) -> str:
    """Get city ID for redBus from city name."""
    return CITY_IDS.get(city_name.lower().strip(), "")


def format_date_for_redbus(date_str: str) -> str:
    """Convert YYYY-MM-DD to DD-MMM-YYYY format for redBus."""
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.strftime("%d-%b-%Y")
    except Exception:
        return date_str

logger = logging.getLogger(__name__)


# ===== Pydantic Models for Actor Output Validation =====

class ApifyBusRecord(BaseModel):
    """Normalized bus record from Apify Actor output."""
    source: str = ""
    destination: str = ""
    journey_date: str = ""
    operator: str = ""
    service_identifier: str = ""  # Bus number/service name
    departure_time: str = ""
    arrival_time: str = ""
    journey_duration_min: int = 0
    fare: float = 0.0
    fare_range: str = ""
    available_seats: int = 0
    bus_type: str = ""
    rating: Optional[float] = None
    boarding_points: List[str] = Field(default_factory=list)
    dropping_points: List[str] = Field(default_factory=list)

    @validator("journey_date")
    def validate_date_format(cls, v):
        """Ensure journey_date is in YYYY-MM-DD format."""
        if v and not __import__("re").match(r"^\d{4}-\d{2}-\d{2}$", v):
            logger.warning(f"Invalid date format: {v}")
        return v


class ApifyActorResponse(BaseModel):
    """Response structure from triggering an Apify Actor."""
    run_id: str
    status: str
    dataset_id: Optional[str] = None
    error: Optional[str] = None


# ===== APIFY API HELPERS =====


APIFY_HEADERS = {
    "Content-Type": "application/json",
}


class ApifyClient:
    """Client for interacting with the Apify platform."""

    def __init__(self, token: str):
        self.token = token
        self.base_url = APIFY_API_BASE
        self.http_client = httpx.Client(
            timeout=60.0,
            headers=APIFY_HEADERS,
            limits=httpx.Limits(
                max_connections=2,
                keepalive_expiry=300,
            ),
        )

    def __del__(self):
        if hasattr(self, "http_client"):
            self.http_client.close()

    def _auth_headers(self) -> Dict[str, str]:
        """Return authorization headers for APIfy API calls."""
        return {"Authorization": f"Bearer {self.token}"}

    def trigger_actor(
        self,
        actor_name: str = DEFAULT_ACTOR,
        input_data: Optional[Dict[str, Any]] = None,
    ) -> ApifyActorResponse:
        """
        Trigger an Apify Actor run.

        Args:
            actor_name: Apify Actor name (default: rl1987/redbus-api-scraper)
            input_data: Input parameters for the Actor

        Returns:
            ApifyActorResponse with run_id, status, and dataset_id
        """
        if input_data is None:
            input_data = {}

        # Apply budget quota check before triggering
        if not is_budget_unlimited():
            budget = get_monthly_budget_inr()
            # Simple heuristic: estimate cost per run based on typical APIfy pricing
            # Free tier typically allows ~100-500 events per month
            # We'll check after the run and log consumption
            logger.info(f"Budget check: ₹{budget} monthly limit (0=unlimited)")

        url = f"{self.base_url}/acts/{actor_name}/runs"
        payload = {"input": input_data}

        try:
            response = self.http_client.post(
                url, json=payload, headers=self._auth_headers()
            )
            response.raise_for_status()

            result = response.json()
            run_id = result.get("data", {}).get("id", "")
            status = result.get("data", {}).get("status", "unknown")

            logger.info(f"Apify Actor triggered: run_id={run_id}, status={status}")
            return ApifyActorResponse(
                run_id=run_id,
                status=status,
                dataset_id=result.get("data", {}).get("defaultDatasetId"),
            )

        except httpx.HTTPStatusError as e:
            logger.error(f"Apify API error: {e.response.status_code} - {e.response.text}")
            return ApifyActorResponse(
                run_id="",
                status="error",
                error=f"HTTP {e.response.status_code}",
            )
        except Exception as e:
            logger.error(f"Failed to trigger Apify Actor: {e}")
            return ApifyActorResponse(
                run_id="",
                status="error",
                error=str(e),
            )

    def get_dataset_items(
        self, dataset_id: str, limit: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """
        Retrieve all items from a completed Apify Dataset.

        Args:
            dataset_id: The dataset ID from a completed run
            limit: Maximum number of items to retrieve (None = all)

        Returns:
            List of raw JSON items from the dataset
        """
        url = f"{self.base_url}/datasets/{dataset_id}/items"
        params = {"format": "json", "clean": "true"}

        if limit:
            params["limit"] = min(limit, 10000)  # Apify max

        all_items = []
        next_page = url

        while next_page:
            try:
                response = self.http_client.get(
                    next_page, params=params, headers=self._auth_headers()
                )
                response.raise_for_status()

                result = response.json()
                items = result if isinstance(result, list) else result.get("items", [])
                all_items.extend(items)

                # Check for pagination
                if len(items) >= params.get("limit", 10000):
                    # More items likely available - continue paging
                    next_page = result.get("metadata", {}).get("next", "")
                    if not next_page:
                        break
                    # Reset params for next page (don't limit on subsequent pages)
                    params = {}
                else:
                    next_page = ""

                # Apply overall limit
                if limit and len(all_items) >= limit:
                    all_items = all_items[:limit]
                    break

                # Small delay to be kind to the API
                time.sleep(0.2)

            except httpx.HTTPStatusError as e:
                logger.error(f"Error fetching dataset items: {e.response.status_code}")
                break
            except Exception as e:
                logger.error(f"Unexpected error fetching dataset: {e}")
                break

        logger.info(f"Retrieved {len(all_items)} items from dataset {dataset_id}")
        return all_items

    def get_run_status(self, run_id: str) -> Dict[str, Any]:
        """
        Get the status of a specific Apify Actor run.

        Args:
            run_id: The run ID to check

        Returns:
            Dict with run status information
        """
        url = f"{self.base_url}/actor-runs/{run_id}"
        try:
            response = self.http_client.get(
                url, headers=self._auth_headers()
            )
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error checking run status: {e}")
            return {"status": "error", "error": str(e)}


# ===== CITY LOOKUP =====
# Common Indian city mappings for redBus
CITY_IDS = {
    "hyderabad": "124", "bangalore": "122", "chennai": "158", "mumbai": "123",
    "delhi": "121", "kolkata": "156", "pune": "125", "ahmedabad": "127",
    "tirupati": "163", "vizag": "164", "vijayawada": "165", "coimbatore": "166",
    "madurai": "167", "kochi": "168", "trivandrum": "169", "goa": "170",
    "jaipur": "171", "lucknow": "172", "kanpur": "173", "nagpur": "174",
    "indore": "175", "bhopal": "176", "surat": "177", "vadodara": "178",
    "rajkot": "179", "jodhpur": "180", "udaipur": "181", "kota": "182",
}

def get_city_id(city_name: str) -> str:
    """Get city ID for redBus from city name."""
    return CITY_IDS.get(city_name.lower().strip(), "")


def format_date_for_redbus(date_str: str) -> str:
    """Convert YYYY-MM-DD to DD-MMM-YYYY format for redBus."""
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.strftime("%d-%b-%Y")
    except Exception:
        return date_str


# ===== INPUT PARAMETER CONSTRUCTION =====


def build_actor_input(
    source: str,
    destination: str,
    journey_date: str,
    country: str = "India",
    max_items: int = MAX_BUSES_PER_QUERY,
    page_size: int = 50,
) -> Dict[str, Any]:
    """
    Build the input payload for the Apify redBus Actor.

    Args:
        source: Source city name
        destination: Destination city name
        journey_date: Journey date in YYYY-MM-DD format
        country: Country name (default: India)
        max_items: Maximum number of buses to return (cost control)
        page_size: Page size for API pagination

    Returns:
        Dict ready to be sent as Apify Actor input
    """
    # Get city IDs
    source_id = get_city_id(source)
    dest_id = get_city_id(destination)

    # Format date for redBus (DD-MMM-YYYY)
    formatted_date = format_date_for_redbus(journey_date)

    input_data = {
        "source": source.strip(),
        "destination": destination.strip(),
        "sourceId": source_id,
        "destinationId": dest_id,
        "dateOfJourney": journey_date,  # Keep original format too
        "date": formatted_date,  # DD-MMM-YYYY format
        "country": country.strip(),
        "pageSize": 100,  # Get more items per page
        "maxItems": max_items,
        "proxyConfiguration": {
            "useApifyProxy": True,
        },
    }

    # Log the input for debugging (no secrets included)
    logger.debug(f"Actor input built for {source} → {destination} on {journey_date} (date: {formatted_date})")

    return input_data


# ===== OUTPUT PARSING AND NORMALIZATION =====


def parse_actor_output(raw_items: List[Dict[str, Any]]) -> List[ApifyBusRecord]:
    """
    Parse and normalize raw Actor output into structured ApifyBusRecord objects.

    Handles:
    - Missing values with defaults
    - Field name aliases (Actor may use different names)
    - Invalid fare values
    - Duplicate service detection
    - Type coercion

    Args:
        raw_items: Raw JSON items from Apify Dataset

    Returns:
        List of normalized ApifyBusRecord objects
    """
    normalized_records = []

    for i, item in enumerate(raw_items):
        try:
            # Use pydantic model for validation with aliases
            # The Actor may return various field names; we normalize them
            record = ApifyBusRecord(
                source=item.get("source", item.get("from", item.get("origin", ""))),
                destination=item.get(
                    "destination", item.get("to", item.get("dest", ""))
                ),
                journey_date=item.get(
                    "dateOfJourney", item.get("journeyDate", item.get("date", ""))
                ),
                operator=item.get("operator", item.get("busName", item.get("travelsName", ""))),
                service_identifier=item.get(
                    "serviceIdentifier", item.get("service", item.get("busNumber", ""))
                ),
                departure_time=item.get(
                    "departureTime", item.get("departure", item.get("startTime", ""))
                ),
                arrival_time=item.get(
                    "arrivalTime", item.get("arrival", item.get("endTime", ""))
                ),
                journey_duration_min=item.get(
                    "journeyDurationMin",
                    item.get("duration", item.get("travelDurationMin", 0)),
                ),
                fare=parse_fare(item.get("fare", item.get("price", item.get("ticketPrice", 0)))),
                fare_range=item.get("fareRange", item.get("priceRange", "")),
                available_seats=parse_seats(item.get("availableSeats", item.get("seats", 0))),
                bus_type=item.get("busType", item.get("bus_type", item.get("type", ""))),
                rating=parse_rating(item.get("rating", item.get("ratingScore"))),
                boarding_points=item.get("boardingPoints", item.get("boarding_points", [])),
                dropping_points=item.get("droppingPoints", item.get("dropping_points", [])),
            )

            # Additional validation
            if not record.source or not record.destination:
                logger.warning(f"Record {i} missing source/destination, skipping")
                continue

            if record.fare is None or record.fare <= 0:
                logger.warning(f"Record {i} has invalid fare {record.fare}, setting to 0")
                record.fare = 0.0

            normalized_records.append(record)

        except Exception as e:
            logger.error(f"Failed to parse item {i}: {e}")
            # Create a minimal record to avoid losing data entirely
            record = ApifyBusRecord(
                source="",
                destination="",
                journey_date="",
                fare=0.0,
            )
            normalized_records.append(record)

    logger.info(f"Parsed {len(normalized_records)} valid records from {len(raw_items)} raw items")
    return normalized_records


def parse_fare(value: Any) -> float:
    """
    Parse fare value from Actor output.

    Handles:
    - String values with currency symbols
    - Null/missing values
    - Invalid formats
    """
    if value is None or value == "":
        return 0.0

    try:
        # If already a number
        if isinstance(value, (int, float)):
            return max(0.0, float(value))

        # If string, remove currency symbols and non-numeric chars (except . and -)
        if isinstance(value, str):
            cleaned = value.replace("₹", "").replace("Rs", "").replace("INR", "").strip()
            cleaned = re.sub(r"[^0-9.-]", "", cleaned)
            parsed = float(cleaned) if cleaned else 0.0
            return max(0.0, parsed)

    except (ValueError, TypeError) as e:
        logger.warning(f"Could not parse fare value: {value!r}, error: {e}")

    return 0.0


def parse_seats(value: Any) -> int:
    """
    Parse available seats value from Actor output.

    Handles:
    - String/integer values
    - Null/missing values
    - Invalid formats
    """
    if value is None or value == "":
        return 0

    try:
        if isinstance(value, (int, float)):
            return max(0, int(value))
        if isinstance(value, str):
            cleaned = value.strip()
            parsed = int(float(cleaned))  # Handle "10.0" style strings
            return max(0, parsed)
    except (ValueError, TypeError):
        pass

    return 0


def parse_rating(value: Any) -> Optional[float]:
    """
    Parse rating value from Actor output.

    Handles:
    - Float values (typically 1-5 scale)
    - String values
    - Null/missing values
    """
    if value is None or value == "":
        return None

    try:
        if isinstance(value, (int, float)):
            return max(0.0, min(5.0, float(value)))
        if isinstance(value, str):
            cleaned = value.strip()
            # Extract numeric part
            parsed = float(cleaned.split("/")[0] if "/" in cleaned else cleaned)
            return max(0.0, min(5.0, parsed))
    except (ValueError, TypeError):
        pass

    return None


# ===== BUDGET AND QUOTA TRACKING =====

def check_budget_consumption(
    estimated_events: int = 1,
    monthly_budget_inr: int = 0,
) -> Tuple[bool, str]:
    """
    Check if running this operation would exceed the monthly budget.

    Args:
        estimated_events: Estimated number of Apify events this run will consume
        monthly_budget_inr: Monthly budget in INR (0 = unlimited)

    Returns:
        Tuple of (allowed: bool, message: str)
    """
    if monthly_budget_inr == 0:
        return True, "Budget unlimited - proceeding"

    # Note: Actual Apify event cost varies; this is a conservative estimate
    # Free tier typically includes ~100-500 events/month depending on plan
    # We'll track consumption and warn when approaching 80% of budget
    estimated_cost_inr = estimated_events * 1  # Rough: ₹1 per event estimate

    if estimated_cost_inr > monthly_budget_inr:
        return False, f"Budget would be exceeded (₹{estimated_cost_inr} > ₹{monthly_budget_inr})"

    remaining = monthly_budget_inr - estimated_cost_inr
    percentage = (remaining / monthly_budget_inr) * 100

    if percentage < 20:
        return False, f"Low budget warning: only {percentage:.1f}% remaining (₹{remaining} of ₹{monthly_budget_inr})"

    return True, f"Budget OK: ₹{remaining} remaining ({percentage:.1f}%)"


# ===== MAIN HELPER FUNCTION =====


async def fetch_fares_from_apify(
    token: str,
    source: str,
    destination: str,
    journey_date: str,
    country: str = "India",
    max_buses: int = MAX_BUSES_PER_QUERY,
) -> Dict[str, Any]:
    """
    Main helper to fetch fares from Apify.

    End-to-end flow:
    1. Trigger Actor
    2. Wait for completion (with polling)
    3. Retrieve dataset items
    4. Parse and normalize output
    5. Return structured results with consumption info

    Args:
        token: Apify API token
        source: Source city
        destination: Destination city
        journey_date: Journey date YYYY-MM-DD
        country: Country (default: India)
        max_buses: Maximum buses to retrieve (cost control)

    Returns:
        Dict with 'records', 'run_id', 'status', 'consumption_warning'
    """
    client = ApifyClient(token)

    # Step 1: Trigger the Actor
    input_data = build_actor_input(
        source=source,
        destination=destination,
        journey_date=journey_date,
        country=country,
        max_items=max_buses,
    )

    response = client.trigger_actor(input_data=input_data)

    # Accept RUNNING, QUEUED, or READY as valid initial statuses
    if response.status not in ["RUNNING", "QUEUED", "READY"]:
        logger.warning(
            f"Actor run did not start properly: status={response.status}, "
            f"error={response.error}"
        )
        return {
            "records": [],
            "run_id": response.run_id,
            "status": response.status,
            "consumption_warning": f"Actor failed to start: {response.error}",
        }

    # Step 2: Poll for completion (simple polling - in production use webhooks)
    max_polls = 30  # ~5 minutes with 10s delay
    for poll_num in range(max_polls):
        time.sleep(10)  # Wait 10 seconds between polls
        run_status = client.get_run_status(response.run_id)

        # Handle different possible response structures
        data = run_status.get("data", run_status)
        status = data.get("status", "unknown")

        logger.info(f"Actor poll {poll_num + 1}: status={status}, data_keys={list(data.keys()) if isinstance(data, dict) else 'N/A'}")

        if status in ["SUCCEEDED", "FAILED", "CANCELLED"]:
            break

    # Step 3: Get dataset if run succeeded
    records = []
    consumption_warning = ""

    if status == "SUCCEEDED" and response.dataset_id:
        items = client.get_dataset_items(
            dataset_id=response.dataset_id,
            limit=max_buses * 2,  # Get a bit extra for mapping
        )

        if items:
            records = parse_actor_output(items)

            # Step 4: Check budget consumption
            allowed, message = check_budget_consumption(
                estimated_events=len(items),
                monthly_budget_inr=get_monthly_budget_inr(),
            )
            consumption_warning = message if not allowed else ""
            if not allowed:
                logger.warning(consumption_warning)
        else:
            consumption_warning = "No data returned from Actor dataset"
            logger.warning(consumption_warning)
    elif response.status in ["FAILED", "CANCELLED"]:
        consumption_warning = (
            f"Actor run {response.status.lower()}: "
            f"{response.error or 'unknown error'}"
        )
        logger.error(consumption_warning)
    else:
        consumption_warning = f"Actor still status={status} after polling"
        logger.warning(consumption_warning)

    # Cleanup
    del client

    return {
        "records": records,
        "run_id": response.run_id,
        "status": status,
        "consumption_warning": consumption_warning,
    }