"""
Email Service Module for Farelytics

Handles sending email notifications via Gmail SMTP.
Implements:
- HTML and plain-text email sending
- Duplicate notification prevention
- Email delivery logging
- SMTP exception handling
- Configurable notification thresholds
- Rate limiting to prevent spam
"""

import logging
import smtplib
import time
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Dict, Any, Optional, Tuple

from config import SMTP_HOST, SMTP_PORT, DEFAULT_SENDER_EMAIL
import os
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
from app.notifications.email_templates import get_email_template

logger = logging.getLogger(__name__)


# ===== RATE LIMITING =====

# Track last email send times per route to prevent duplicate/spam emails
_last_email_times: Dict[str, float] = {}

# Minimum seconds between emails for the same route
MIN_SECONDS_BETWEEN_EMAILS = 300  # 5 minutes


def should_send_email(route_identifier: str) -> bool:
    """
    Check if enough time has passed since the last email for this route.

    Args:
        route_identifier: Unique identifier for the route (e.g., "Hyderabad-Bangalore")

    Returns:
        True if enough time has passed, False otherwise
    """
    last_time = _last_email_times.get(route_identifier, 0)
    current_time = time.time()
    elapsed = current_time - last_time

    if elapsed >= MIN_SECONDS_BETWEEN_EMAILS:
        return True

    remaining = MIN_SECONDS_BETWEEN_EMAILS - elapsed
    logger.debug(
        f"Rate limiting email for {route_identifier}: "
        f"wait {remaining:.0f}s more (last sent {elapsed:.0f}s ago)"
    )
    return False


def record_email_sent(route_identifier: str) -> None:
    """Record that an email was sent for this route."""
    _last_email_times[route_identifier] = time.time()
    logger.info(f"Recorded email sent for route {route_identifier}")


# ===== SMTP EMAIL SENDER =====


class GmailSMTPClient:
    """
    Gmail SMTP client for sending fare alerts.

    Features:
    - TLS encryption (STARTTLS)
    - HTML and plain-text email formats
    - Exception handling for common SMTP errors
    - Email delivery status tracking
    - Configurable sender and receiver
    """

    def __init__(
        self,
        smtp_host: str = SMTP_HOST,
        smtp_port: int = SMTP_PORT,
        sender_email: str = DEFAULT_SENDER_EMAIL,
        receiver_email: Optional[str] = None,
    ):
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.sender_email = sender_email
        self.receiver_email = receiver_email or sender_email

    def send(
        self,
        subject: str,
        html_body: str,
        plain_body: str,
        sender_email: Optional[str] = None,
        receiver_email: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Send an email via Gmail SMTP.

        Args:
            subject: Email subject line
            html_body: HTML email body
            plain_body: Plain-text email body
            sender_email: Optional override for sender
            receiver_email: Optional override for receiver

        Returns:
            Dict with send status and details
        """
        sender = sender_email or self.sender_email
        receiver = receiver_email or self.receiver_email

        # Create message container
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = sender
        msg["To"] = receiver

        # Attach both plain and HTML versions
        part1 = MIMEText(plain_body, "plain", _charset="utf-8")
        part2 = MIMEText(html_body, "html", _charset="utf-8")

        msg.attach(part1)
        msg.attach(part2)

        try:
            # Connect to Gmail SMTP server
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                server.ehlo()
                server.starttls()  # Upgrade to secure connection
                server.ehlo()

                # Login - in production, use app password for Gmail with 2FA
                # For development, would use environment variable password
                password = self._get_smtp_password()
                server.login(sender, password)

                # Send the email
                server.send_message(msg)

            # Record that email was sent
            route_id = context.get("route_identifier", "unknown") if "context" in dir() else "unknown"
            record_email_sent(route_id)

            logger.info(f"Email sent successfully from {sender} to {receiver}")
            return {
                "success": True,
                "sent_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "sender": sender,
                "receiver": receiver,
                "subject": subject,
            }

        except smtplib.SMTPAuthenticationError as e:
            logger.error(f"SMTP authentication failed: {e}")
            return {
                "success": False,
                "error": "authentication",
                "message": "Gmail login failed - check credentials",
            }
        except smtplib.SMTPException as e:
            logger.error(f"SMTP error: {e}")
            return {
                "success": False,
                "error": "smtp",
                "message": f"SMTP error: {str(e)}",
            }
        except Exception as e:
            logger.error(f"Unexpected error sending email: {e}")
            return {
                "success": False,
                "error": "unexpected",
                "message": f"Failed to send email: {str(e)}",
            }

    def _get_smtp_password(self) -> str:
        """Get SMTP password - in production from env vars, with fallback."""
        import os
        password = os.getenv("SMTP_PASSWORD", "")
        if not password:
            logger.warning("SMTP_PASSWORD not set in environment")
        return password


# ===== NOTIFICATION LOGIC =====


class NotificationService:
    """
    High-level notification service that handles:
    - Fare decrease alerts
    - Significant fare increase alerts
    - BOOK NOW recommendations
    - WAIT recommendations
    - Duplicate prevention
    """

    def __init__(
        self,
        smtp_client: Optional[GmailSMTPClient] = None,
        observation_repository=None,
    ):
        self.smtp_client = smtp_client or GmailSMTPClient()
        self.observation_repository = observation_repository
        self.sent_notifications: set = set()  # Track notification IDs

    def should_send_notification(
        self,
        bus_service_id: str,
        notification_type: str,
    ) -> bool:
        """
        Check if a notification should be sent (duplicate prevention).

        Uses combination of:
        - Rate limiting (per-route cooldown)
        - Recent notification log check
        - Unique notification ID based on type and timing
        """
        # Check rate limiting
        route_id = f"route_{bus_service_id}"
        if not should_send_email(route_id):
            return False

        # Generate unique notification key
        notification_key = f"{bus_service_id}_{notification_type}_{int(time.time() // 300)}"  # 5-min buckets

        # Check if we already sent a very similar notification recently
        if notification_key in self.sent_notifications:
            logger.debug(
                f"Skipping duplicate {notification_type} notification for {bus_service_id}"
            )
            return False

        return True

    def send_fare_decrease_alert(
        self,
        bus_service_id: str,
        source: str,
        dest: str,
        journey_date: str,
        operator: str,
        current_fare: float,
        previous_fare: float,
        analysis: Dict[str, Any],
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Send a fare decrease alert email.

        Triggered when current fare is lower than previous observation.
        """
        change_percent = (
            ((current_fare - previous_fare) / previous_fare) * 100
            if previous_fare > 0
            else 0
        )

        # Determine recommendation based on analysis
        recommendation = analysis.get("recommendation", "BOOK NOW")
        if recommendation != "BOOK NOW":
            recommendation = "BOOK NOW"  # Force BOOK NOW for fare decreases

        # Get email template
        template_data = {
            "recommendation": recommendation,
            "current_fare": current_fare,
            "previous_fare": previous_fare,
            "change_percent": change_percent,
            "source": source,
            "dest": dest,
            "journey_date": journey_date,
            "operator": operator,
            "trend": analysis.get("trend", ""),
        }

        email_result = get_email_template("html", **template_data)

        # Send the email
        send_result = self.smtp_client.send(
            subject=email_result["subject"],
            html_body=email_result["html"],
            plain_body=email_result["plain"],
        )

        # Record this notification
        if send_result.get("success"):
            route_id = f"{source}_{dest}_{journey_date}"
            record_email_sent(route_id)
            self.sent_notifications.add(
                f"{bus_service_id}_fare_drop"
            )

        return send_result

    def send_significant_increase_alert(
        self,
        bus_service_id: str,
        source: str,
        dest: str,
        journey_date: str,
        operator: str,
        current_fare: float,
        previous_fare: float,
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Send a significant fare increase alert email.

        Triggered when current fare is significantly higher than previous.
        """
        change_percent = (
            ((current_fare - previous_fare) / previous_fare) * 100
            if previous_fare > 0
            else 0
        )

        # Recommendation for significant increases
        recommendation = "MONITOR"  # Wait and see

        template_data = {
            "recommendation": recommendation,
            "current_fare": current_fare,
            "previous_fare": previous_fare,
            "change_percent": change_percent,
            "source": source,
            "dest": dest,
            "journey_date": journey_date,
            "operator": operator,
        }

        email_result = get_email_template("html", **template_data)

        send_result = self.smtp_client.send(
            subject=email_result["subject"],
            html_body=email_result["html"],
            plain_body=email_result["plain"],
        )

        if send_result.get("success"):
            route_id = f"{source}_{dest}_{journey_date}"
            record_email_sent(route_id)
            self.sent_notifications.add(
                f"{bus_service_id}_fare_increase"
            )

        return send_result

    def send_recommendation_email(
        self,
        bus_service_id: str,
        source: str,
        dest: str,
        journey_date: str,
        operator: str,
        current_fare: float,
        previous_fare: float,
        recommendation: str,
        reason: str,
        **kwargs,
    ) -> Dict[str, Any]:
        """
        Send a general recommendation email (BOOK NOW, WAIT, or MONITOR).

        This is the primary email type for the recommendation engine output.
        """
        change_percent = (
            ((current_fare - previous_fare) / previous_fare) * 100
            if previous_fare > 0
            else 0
        )

        template_data = {
            "recommendation": recommendation,
            "current_fare": current_fare,
            "previous_fare": previous_fare,
            "change_percent": change_percent,
            "source": source,
            "dest": dest,
            "journey_date": journey_date,
            "operator": operator,
            "reason": reason,
            # Add any extra kwargs as template data
            **kwargs,
        }

        email_result = get_email_template("html", **template_data)

        send_result = self.smtp_client.send(
            subject=email_result["subject"],
            html_body=email_result["html"],
            plain_body=email_result["plain"],
        )

        # Record notification regardless (but rate limiting prevents duplicates)
        if send_result.get("success"):
            route_id = f"{source}_{dest}_{journey_date}"
            record_email_sent(route_id)

        return send_result