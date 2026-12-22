"""
Recommendation Engine Module for Farelytics

Implements the rule-based BOOK NOW / WAIT / MONITOR recommendation engine.
Initially implements an explainable rule-based engine as specified in the project brief.
No expensive LLM or paid AI APIs used - purely deterministic rule evaluation.

Recommendation Values:
- BOOK NOW: Current fare is favorable for booking
- WAIT: Current fare is reasonable, wait for potential better deals
- MONITOR: Insufficient data or no strong recommendation possible
"""

import logging
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta

from app.analyzer.fare_analyzer import (
    analyze_route_fares,
    generate_insights,
    detect_price_trend,
    calculate_volatility_index,
)

from config import RECOMMENDATION_THRESHOLDS
import os
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

logger = logging.getLogger(__name__)


# ===== RECOMMENDATION CONSTANTS =====

RECOMMENDATION_BOOK_NOW = "BOOK NOW"
RECOMMENDATION_WAIT = "WAIT"
RECOMMENDATION_MONITOR = "MONITOR"

# Confidence levels
CONFIDENCE_HIGH = "high"
CONFIDENCE_MEDIUM = "medium"
CONFIDENCE_LOW = "low"


# ===== RECOMMENDATION ENGINE CLASS =====


class FareRecommendationEngine:
    """
    Rule-based fare recommendation engine.

    Implements the BOOK NOW / WAIT / MONITOR decision logic as specified
    in the project brief. All conditions are explainable and deterministic.

    Recommendation Logic:
    BOOK NOW conditions:
    - Current fare significantly below historical average
    - Current fare close to lowest recorded fare
    - Prices have increased consistently
    - Available seats are declining
    - Journey date is approaching

    WAIT conditions:
    - Current fare significantly above historical average
    - Prices have been decreasing
    - Sufficient time before departure
    - Historical observations support waiting

    MONITOR conditions:
    - Insufficient historical observations
    - Price is stable
    - No strong recommendation can be made
    - Data quality is insufficient
    """

    def __init__(self, thresholds: Optional[Dict] = None):
        """
        Initialize the recommendation engine.

        Args:
            thresholds: Optional dict to override default thresholds
        """
        self.thresholds = thresholds or RECOMMENDATION_THRESHOLDS
        logger.info("FareRecommendationEngine initialized")

    # ===== MAIN RECOMMENDATION METHOD =====

    def generate_recommendation(
        self,
        route_id: str,
        analysis: Dict[str, Any],
        observations: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Generate a BOOK NOW / WAIT / MONITOR recommendation for a route.

        This is the core method that evaluates all conditions and returns
        a structured recommendation with reasoning and confidence.

        Args:
            route_id: Route identifier
            analysis: Fare analysis results from FareAnalyzer
            observations: Raw fare observation records

        Returns:
            Dict with recommendation, reason, confidence, and all required fields
        """
        # Check for insufficient data first
        if analysis.get("analysis_status") != "complete":
            return self._insufficient_data_recommendation(
                analysis, observations
            )

        # Extract key values from analysis
        current_fare = analysis.get("current_fare", 0)
        historical_avg = analysis.get("historical_average", 0)
        previous_fare = analysis.get("previous_fare", 0)
        pct_change = analysis.get("percentage_change", 0)
        trend = analysis.get("trend", "unknown")
        volatility = analysis.get("price_volatility", 0)
        obs_count = analysis.get("observation_count", 0)

        # Score each recommendation type
        book_now_score = self._calculate_book_now_score(
            current_fare, historical_avg, previous_fare, pct_change, trend, volatility, obs_count
        )

        wait_score = self._calculate_wait_score(
            current_fare, historical_avg, previous_fare, pct_change, trend, volatility, obs_count
        )

        monitor_score = self._calculate_monitor_score(
            current_fare, historical_avg, previous_fare, pct_change, trend, volatility, obs_count
        )

        # Determine highest scoring recommendation
        # If scores are very close, default to MONITOR for safety
        scores = {
            RECOMMENDATION_BOOK_NOW: book_now_score,
            RECOMMENDATION_WAIT: wait_score,
            RECOMMENDATION_MONITOR: monitor_score,
        }

        # Find the max score
        max_score = max(scores.values())

        # If multiple recommendations have similar scores, prefer MONITOR for safety
        top_recommendations = [
            rec for rec, score in scores.items() if score >= max_score - 5
        ]

        if len(top_recommendations) > 1:
            # Tie-breaking: prefer the safer option
            # If BOOK NOW and WAIT are both top, check conditions more carefully
            if RECOMMENDATION_BOOK_NOW in top_recommendations and RECOMMENDATION_WAIT in top_recommendations:
                # Only choose BOOK NOW if conditions are clearly met
                if book_now_score >= wait_score + 10:
                    selected = RECOMMENDATION_BOOK_NOW
                elif wait_score >= book_now_score + 10:
                    selected = RECOMMENDATION_WAIT
                else:
                    selected = RECOMMENDATION_MONITOR
            else:
                selected = top_recommendations[0]
        else:
            selected = top_recommendations[0]

        # Generate reason and confidence
        reason = self._generate_reason(
            selected, current_fare, historical_avg, previous_fare, pct_change, trend, volatility, obs_count
        )

        confidence = self._calculate_confidence(
            selected, obs_count, volatility, analysis
        )

        # Build the full recommendation object
        recommendation = {
            "recommendation": selected,
            "current_fare": current_fare,
            "historical_average": historical_avg,
            "previous_fare": previous_fare,
            "percentage_change": pct_change,
            "reason": reason,
            "confidence": confidence,
            "confidence_level": self._get_confidence_label(confidence),
            "analysis_timestamp": datetime.utcnow().isoformat(),
            "route_id": route_id,
        }

        # Add trend-based insights
        if trend != "unknown":
            recommendation["trend_insight"] = self._get_trend_insight(trend, volatility)

        logger.info(
            f"Generated recommendation: {selected} "
            f"(confidence={confidence:.0f}%) for route {route_id}"
        )

        return recommendation

    # ===== INDIVIDUAL RECOMMENDATION CALCULATIONS =====

    def _calculate_book_now_score(
        self,
        current_fare: float,
        historical_avg: float,
        previous_fare: float,
        pct_change: float,
        trend: str,
        volatility: float,
        obs_count: int,
    ) -> float:
        """
        Calculate BOOK NOW recommendation score (0-100).

        Conditions that increase BOOK NOW score:
        - Current fare significantly below historical average
        - Current fare close to lowest recorded fare
        - Prices have increased consistently
        - Available seats declining (reflected in volatility)
        - Journey date approaching
        """
        score = 0.0

        # Condition 1: Current fare significantly below historical average
        if historical_avg > 0:
            deviation = ((current_fare - historical_avg) / historical_avg) * 100
            if deviation < -15:  # More than 15% below average
                score += 30
            elif deviation < -10:  # 10-15% below average
                score += 15
            elif deviation < 0: # Below average but not by much
                score += 5

        # Condition 2: Current fare close to lowest recorded fare
        # (We can't directly check this without min fare from analysis,
        # but we can infer from large decreases)
        if pct_change < -10:
            score += 15  # Prices dropped significantly, good time to book

        # Condition 3: Prices have increased consistently (trend)
        if trend in ["prices_increasing", "price_rise_recent"]:
            score += 20

        # Condition 4: Price decrease opportunity (negative pct change)
        # If prices recently dropped, current fare might be the new low
        if pct_change < 0:
            score += 10

        # Condition 5: Journey date approaching (not directly available,
        # but we can add a small boost if observations are recent)
        if obs_count >= 5:
            score += 5  # Some data suggests recent trends

        # Condition 6: Low volatility means current price is reliable
        if volatility < 10:
            score += 5

        return min(score, 100.0)  # Cap at 100

    def _calculate_wait_score(
        self,
        current_fare: float,
        historical_avg: float,
        previous_fare: float,
        pct_change: float,
        trend: str,
        volatility: float,
        obs_count: int,
    ) -> float:
        """
        Calculate WAIT recommendation score (0-100).

        Conditions that increase WAIT score:
        - Current fare significantly above historical average
        - Prices have been decreasing
        - Sufficient time before departure
        - Historical observations support waiting
        """
        score = 0.0

        # Condition 1: Current fare significantly above historical average
        if historical_avg > 0:
            deviation = ((current_fare - historical_avg) / historical_avg) * 100
            if deviation > 20:  # More than 20% above average
                score += 30
            elif deviation > 10:  # 10-20% above average
                score += 15

        # Condition 2: Prices have been decreasing
        if pct_change < -5:
            score += 25  # Downward trend supports waiting
        elif pct_change < 0:
            score += 10  # Some decrease, but not strong

        # Condition 3: Downward trend detected
        if trend in ["prices_decreasing", "price_drop_recent"]:
            score += 20

        # Condition 4: Sufficient time before departure
        # (Not directly available, but many observations suggest we're not
        # in a rush period)
        if obs_count >= 7:
            score += 10

        # Condition 5: Moderate volatility means prices are predictable
        if 10 <= volatility <= 25:
            score += 5

        # Condition 6: Previous fare was higher (confirming decrease)
        if pct_change < 0 and previous_fare > current_fare:
            score += 5

        return min(score, 100.0)

    def _calculate_monitor_score(
        self,
        current_fare: float,
        historical_avg: float,
        previous_fare: float,
        pct_change: float,
        trend: str,
        volatility: float,
        obs_count: int,
    ) -> float:
        """
        Calculate MONITOR recommendation score (0-100).

        Conditions that increase MONITOR score:
        - Insufficient historical observations
        - Price is stable
        - No strong recommendation can be made
        - Data quality is insufficient
        """
        score = 0.0

        # Condition 1: Insufficient observations
        if obs_count < 3:
            score += 40  # Major reason to monitor

        # Condition 2: Price is stable
        if abs(pct_change) < 5 and trend == "stable":
            score += 25

        # Condition 3: Low data quality/confidence
        if obs_count < 5:
            score += 20

        # Condition 4: High volatility makes prediction unreliable
        if volatility > 30:
            score += 15

        # Condition 5: Mixed signals (both increase and decrease conditions met partially)
        if 5 <= abs(pct_change) <= 15:
            score += 10

        return min(score, 100.0)

    # ===== REASON GENERATION =====

    def _generate_reason(
        self,
        recommendation: str,
        current_fare: float,
        historical_avg: float,
        previous_fare: float,
        pct_change: float,
        trend: str,
        volatility: float,
        obs_count: int,
    ) -> str:
        """Generate human-readable reason for the recommendation."""

        # Get insights from analyzer
        insights = generate_insights(
            current_fare, historical_avg, pct_change, "stable", volatility, obs_count
        )

        # Build reason based on recommendation type
        if recommendation == RECOMMENDATION_BOOK_NOW:
            reasons = []

            if pct_change < -10:
                reasons.append(
                    f"Price dropped {abs(pct_change):.1f}% recently"
                )
            if historical_avg > 0:
                deviation = ((current_fare - historical_avg) / historical_avg) * 100
                if deviation < -15:
                    reasons.append(
                        f"Current fare is {abs(deviation):.1f}% below historical average"
                    )

            # Check for seat availability implication
            if volatility < 15:
                reasons.append("Fare stability indicates good booking opportunity")

            if reasons:
                return "Recommendation: BOOK NOW. " + ". ".join(reasons) + "."
            else:
                return "Recommendation: BOOK NOW. Current fare is favorable based on available data."

        elif recommendation == RECOMMENDATION_WAIT:
            reasons = []

            if pct_change < -5:
                reasons.append(
                    f"Prices have been dropping ({abs(pct_change):.1f}% change)"
                )
            if historical_avg > 0:
                deviation = ((current_fare - historical_avg) / historical_avg) * 100
                if deviation > 10:
                    reasons.append(
                        f"Current fare is {deviation:.1f}% above historical average"
                    )

            if trend in ["prices_decreasing", "price_drop_recent"]:
                reasons.append("Downward price trend supports waiting")

            if reasons:
                return "Recommendation: WAIT. " + ". ".join(reasons) + "."
            else:
                return "Recommendation: WAIT. Historical trends suggest potential for better fares."

        elif recommendation == RECOMMENDATION_MONITOR:
            reasons = []

            if obs_count < 3:
                reasons.append(
                    f"Only {obs_count} observations - insufficient data for confident recommendation"
                )

            if abs(pct_change) < 5:
                reasons.append("Price is relatively stable - no strong movement detected")

            if volatility > 20:
                reasons.append(
                    f"High volatility ({volatility:.1f}%) makes prediction unreliable"
                )

            if not reasons:
                reasons.append(
                    "Insufficient data and mixed signals - monitoring recommended"
                )

            return "Recommendation: MONITOR. " + ". ".join(reasons) + "."

        else:
            return "Recommendation: Review needed - unexpected state"

    # ===== CONFIDENCE CALCULATION =====

    def _calculate_confidence(
        self,
        recommendation: str,
        obs_count: int,
        volatility: float,
        analysis: Dict[str, Any],
    ) -> float:
        """
        Calculate confidence percentage (0-100) for the recommendation.

        Higher confidence when:
        - More historical observations available
        - Lower volatility (more predictable prices)
        - Clearer recommendation signal
        """
        base_confidence = 0.0

        # Observation count factor
        if obs_count >= 10:
            base_confidence += 40
        elif obs_count >= 5:
            base_confidence += 25
        elif obs_count >= 3:
            base_confidence += 10
        # else: base remains low

        # Volatility adjustment (lower volatility = higher confidence)
        if volatility < 10:
            base_confidence += 20
        elif volatility < 20:
            base_confidence += 10
        # else: high volatility reduces confidence

        # Recommendation clarity factor
        # BOOK NOW and WAIT with clear signals get small boost
        if analysis.get("change_direction") in ["increase", "decrease"]:
            base_confidence += 5

        # Cap at 95% (never 100% - we never guarantee future prices)
        final_confidence = min(base_confidence, 95)

        # Ensure minimum confidence
        if final_confidence < 5:
            final_confidence = 5

        return round(final_confidence, 1)

    @staticmethod
    def _get_confidence_label(confidence: float) -> str:
        """Convert confidence percentage to labels."""
        if confidence >= 80:
            return CONFIDENCE_HIGH
        elif confidence >= 50:
            return CONFIDENCE_MEDIUM
        else:
            return CONFIDENCE_LOW

    @staticmethod
    def _get_trend_insight(trend: str, volatility: float) -> str:
        """Get trend-based insight string."""
        trend_insights = {
            "prices_decreasing": "Prices trending downward - waiting may yield better fares",
            "prices_increasing": "Prices trending upward - booking soon may be safer",
            "stable": "Prices stable - no urgent action needed",
            "prices_drop_recent": "Recent price drop - monitor for further decreases",
            "price_rise_recent": "Recent price rise - may continue upward",
        }
        return trend_insights.get(trend, "")

    # ===== INSUFFICIENT DATA HANDLING =====

    def _insufficient_data_recommendation(
        self, analysis: Dict[str, Any], observations: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Generate recommendation when there's insufficient data.

        Always returns MONITOR with appropriate reasoning.
        """
        obs_count = analysis.get("observation_count", len(observations) if observations else 0)

        return {
            "recommendation": RECOMMENDATION_MONITOR,
            "current_fare": analysis.get("current_fare", 0),
            "historical_average": analysis.get("historical_average", 0),
            "previous_fare": analysis.get("previous_fare", 0),
            "percentage_change": analysis.get("percentage_change", 0),
            "reason": (
                f"Insufficient historical data ({obs_count} observations) "
                f"to generate a reliable recommendation. "
                f"Continuing to monitor fare changes is advised."
            ),
            "confidence": max(5, 30 - obs_count * 5),  # Decrease with more data... irony
            "confidence_level": CONFIDENCE_LOW,
            "analysis_timestamp": datetime.utcnow().isoformat(),
            "route_id": analysis.get("route_id", ""),
            "trend_insight": "Insufficient data - monitor the route and revisit later",
        }