"""
Fare Analyzer Module for Farelytics

Analyzes historical fare data to identify price trends, calculate statistics,
and provide the data foundation for the recommendation engine.

Key Features:
- Retrieve historical fare observations from Supabase
- Calculate statistics: min, max, avg, volatility
- Compare current vs previous prices
- Calculate percentage changes
- Detect trends (increasing, decreasing, stable)
- Generate insights for recommendation engine
"""

import logging
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime, timedelta

from app.database.supabase_client import FareObservationsRepository
from app.scraper.data_mapper import calculate_percentage_change, calculate_statistics

logger = logging.getLogger(__name__)


# ===== CORE ANALYSIS FUNCTIONS =====


def analyze_route_fares(
    route_id: str,
    observations_repository: FareObservationsRepository,
    min_observations: int = 3,
) -> Dict[str, Any]:
    """
    Perform comprehensive fare analysis for a route.

    Args:
        route_id: The route identifier
        observations_repository: Repository for fare observations
        min_observations: Minimum observations needed for analysis

    Returns:
        Dict with complete analysis results
    """
    # Get observations and check sufficiency
    observations, has_sufficient_data = (
        observations_repository.get_price_history_for_analysis(route_id, min_observations)
    )

    if not has_sufficient_data or len(observations) < min_observations:
        return {
            "route_id": route_id,
            "analysis_status": "insufficient_data",
            "observation_count": len(observations),
            "has_sufficient_data": False,
            "current_fare": 0,
            "historical_average": 0,
            "previous_fare": 0,
            "percentage_change": 0,
            "lowest_fare": 0,
            "highest_fare": 0,
            "price_volatility": 0,
            "trend": "unknown",
            "insufficient_data_reason": f"Only {len(observations)} observations, need {min_observations}+",
        }

    # Extract fare values
    fares = [obs.get("fare", 0) for obs in observations if obs.get("fare") is not None]

    if not fares:
        return {
            "route_id": route_id,
            "analysis_status": "no_valid_fares",
            "observation_count": len(observations),
            "has_sufficient_data": True,
            "current_fare": 0,
            "historical_average": 0,
            "previous_fare": 0,
            "percentage_change": 0,
            "lowest_fare": 0,
            "highest_fare": 0,
            "price_volatility": 0,
            "trend": "unknown",
        }

    # Calculate statistics
    stats = calculate_statistics(fares)

    # Sort by date to get latest vs previous
    sorted_obs = sorted(observations, key=lambda x: x.get("observed_at", ""))

    # Latest (most recent) observation
    latest_observation = sorted_obs[-1]
    previous_observation = sorted_obs[-2] if len(sorted_obs) >= 2 else None

    latest_fare = latest_observation.get("fare", 0)
    previous_fare = previous_observation.get("fare", 0) if previous_observation else latest_fare

    # Calculate percentage change
    pct_change, change_direction = calculate_percentage_change(latest_fare, previous_fare)

    # Determine trend direction
    if len(fares) >= 3:
        # Compare first half vs second half
        mid = len(fares) // 2
        first_half_avg = sum(sorted(fares)[:mid]) / mid
        second_half_avg = sum(sorted(fares)[mid:]) / (len(fares) - mid)

        if second_half_avg > first_half_avg * 1.05:
            trend = "increasing"
        elif second_half_avg < first_half_avg * 0.95:
            trend = "decreasing"
        else:
            trend = "stable"
    else:
        trend = "unknown" if change_direction == "increase" else "unknown"

    # Latest observation is effectively "current" fare
    current_fare = latest_fare

    # Identify lowest and highest recorded fares
    lowest_fare = min(fares)
    highest_fare = max(fares)

    # Price volatility (coefficient of variation as percentage)
    if stats["mean"] > 0 and stats["std_dev"] > 0:
        price_volatility = (stats["std_dev"] / stats["mean"]) * 100
    else:
        price_volatility = 0

    # Normalize volatility to 0-100 scale (cap at 50% for reasonable range)
    price_volatility = min(price_volatility, 50.0)

    # Determine overall trend label
    if trend == "decreasing" and change_direction == "decrease":
        trend_label = "prices_decreasing"
    elif trend == "increasing" and change_direction == "increase":
        trend_label = "prices_increasing"
    elif change_direction == "decrease":
        trend_label = "price_drop_recent"
    elif change_direction == "increase":
        trend_label = "price_rise_recent"
    else:
        trend_label = "stable"

    return {
        "route_id": route_id,
        "analysis_status": "complete",
        "observation_count": len(observations),
        "has_sufficient_data": True,
        "current_fare": latest_fare,
        "historical_average": round(stats["mean"], 2),
        "previous_fare": previous_fare,
        "percentage_change": round(pct_change, 2),
        "lowest_fare": lowest_fare,
        "highest_fare": highest_fare,
        "price_volatility": round(price_volatility, 2),
        "trend": trend_label,
        "change_direction": change_direction,
        "insights": generate_insights(
            latest_fare,
            stats["mean"],
            pct_change,
            change_direction,
            price_volatility,
            len(observations),
        ),
    }


def generate_insights(
    current_fare: float,
    historical_average: float,
    percentage_change: float,
    change_direction: str,
    price_volatility: float,
    observation_count: int,
) -> List[str]:
    """
    Generate human-readable insights from fare analysis.

    Args:
        current_fare: Latest fare observation
        historical_average: Average of all historical fares
        percentage_change: % change from previous observation
        change_direction: "increase", "decrease", or "stable"
        price_volatility: Volatility percentage
        observation_count: Number of observations in history

    Returns:
        List of insight strings
    """
    insights = []

    # Data quality indicator
    if observation_count >= 10:
        insights.append(f"Based on {observation_count} historical observations")
    elif observation_count >= 3:
        insights.append(f"Based on {observation_count} historical observations (limited data)")
    else:
        insights.append("Insufficient historical data for reliable analysis")

    # Current fare vs average
    if historical_average > 0:
        deviation_pct = ((current_fare - historical_average) / historical_average) * 100
        if abs(deviation_pct) > 15:
            if deviation_pct > 0:
                insights.append(
                    f"Current fare is {abs(deviation_pct):.1f}% above historical average"
                )
            else:
                insights.append(
                    f"Current fare is {abs(deviation_pct):.1f}% below historical average"
                )

    # Price change direction
    if change_direction == "increase":
        insights.append("Prices have been rising recently")
    elif change_direction == "decrease":
        insights.append("Prices have been dropping recently")
    else:
        insights.append("Prices have been relatively stable")

    # Volatility indicator
    if price_volatility > 15:
        insights.append(f"High price volatility ({price_volatility:.1f}%) - fares fluctuate significantly")
    elif price_volatility > 5:
        insights.append(f"Moderate price volatility ({price_volatility:.1f}%)")
    else:
        insights.append("Low price stability - fares are consistent")

    # Observation-based confidence
    if observation_count >= 10:
        insights.append("High confidence: sufficient historical data available")
    elif observation_count >= 5:
        insights.append("Medium confidence: limited but usable historical data")
    else:
        insights.append("Low confidence: insufficient data for reliable patterns")

    return insights


# ===== TREND ANALYSIS =====


def detect_price_trend(
    observations: List[Dict[str, Any]],
    window: int = 5,
) -> Dict[str, str]:
    """
    Detect price trend using a moving window approach.

    Args:
        observations: List of fare observation dicts (sorted by date ascending)
        window: Number of recent observations to analyze

    Returns:
        Dict with trend classification
    """
    if len(observations) < window + 1:
        return {"trend": "insufficient_data", "direction": "unknown"}

    # Take the most recent 'window' observations
    recent = observations[-window:]

    # Extract fares in chronological order
    fares = [obs.get("fare", 0) for obs in recent if obs.get("fare") is not None]

    if len(fares) < 2:
        return {"trend": "stable", "direction": "unknown"}

    # Simple linear trend: compare first half vs second half
    mid = len(fares) // 2
    if mid < 1:
        return {"trend": "stable", "direction": "unknown"}

    first_avg = sum(fares[:mid]) / mid
    second_avg = sum(fares[mid:]) / (len(fares) - mid)

    if second_avg > first_avg * 1.03:
        return {"trend": "increasing", "direction": "prices_rising"}
    elif second_avg < first_avg * 0.97:
        return {"trend": "decreasing", "direction": "prices_dropping"}
    else:
        return {"trend": "stable", "direction": "prices_stable"}


# ===== VOLATILITY CALCULATION =====


def calculate_volatility_index(
    fares: List[float]
) -> Dict[str, float]:
    """
    Calculate volatility index for a series of fares.

    Returns:
        Dict with volatility metrics
    """
    if len(fares) < 2:
        return {"volatility_index": 0, "coefficient_of_variation": 0, "range_percent": 0}

    import statistics

    mean_fare = statistics.mean(fares)
    std_dev = statistics.stdev(fares) if len(fares) > 1 else 0

    # Coefficient of variation (percentage)
    cv = (std_dev / mean_fare) * 100 if mean_fare > 0 else 0

    # Range as percentage of mean
    fare_range = (max(fares) - min(fares)) / mean_fare * 100 if mean_fare > 0 else 0

    # Volatility index: weighted combination
    volatility_index = min((cv + fare_range) / 2, 100)

    return {
        "volatility_index": round(volatility_index, 2),
        "coefficient_of_variation": round(cv, 2),
        "range_percent": round(fare_range, 2),
    }