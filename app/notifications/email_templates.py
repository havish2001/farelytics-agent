"""
Email Templates Module for Farelytics

Provides HTML and plain-text email templates for fare alerts.
Templates are designed per the project brief specifications:
- Subject lines with specific format
- Route, journey date, operator, fare information
- Recommendation and reason formatting
- Duplicate prevention considerations
"""

import logging
from typing import Dict, Any, Optional
from datetime import datetime

logger = logging.getLogger(__name__)


# ===== SUBJECT LINE TEMPLATES =====

SUBJECT_TEMPLATES = {
    "fare_dropped": "Bus Fare Alert – {source} to {dest} – Price Dropped",
    "significant_increase": "Bus Fare Alert – {source} to {dest} – Price Increased",
    "book_now": "Bus Fare Recommendation – {source} to {dest} – BOOK NOW",
    "wait": "Bus Fare Recommendation – {source} to {dest} – WAIT",
    "monitor": "Bus Fare Update – {source} to {dest} – MONITOR",
    "fare_stable": "Bus Fare Update – {source} to {dest} – Price Stable",
}

# ===== HTML EMAIL TEMPLATE =====


HTML_EMAIL_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Bus Fare Alert</title>
    <style>
        body {{
            font-family: Arial, sans-serif, "Helvetica Neue", Helvetica, Arial;
            line-height: 1.6;
            color: #333333;
            margin: 0;
            padding: 0;
            background-color: #f4f4f4;
        }}
        .email-container {{
            max-width: 600px;
            margin: 0 auto;
            background-color: #ffffff;
            border: 1px solid #dddddd;
            border-radius: 8px;
            overflow: hidden;
        }}
        .header {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 20px 24px;
        }}
        .header h1 {{
            margin: 0;
            font-size: 22px;
            font-weight: 600;
        }}
        .content {{
            padding: 24px;
            border-bottom: 1px solid #eeeeee;
        }}
        .content h2 {{
            color: #555555;
            font-size: 18px;
            margin-top: 0;
            padding-bottom: 10px;
            border-bottom: 2px solid #eeeeee;
        }}
        .fare-details {{
            background: #f9f9f9;
            padding: 16px;
            border-radius: 4px;
            margin: 16px 0;
        }}
        .fare-details p {{
            margin: 8px 0;
            font-size: 16px;
        }}
        .fare-details span {{
            font-weight: bold;
            color: #555555;
        }}
        .recommendation-box {{
            padding: 16px;
            border-radius: 4px;
            margin: 16px 0;
            font-weight: bold;
            font-size: 18px;
        }}
        .recommendation-box.book-now {{
            background-color: #d4edda;
            color: #155724;
            border: 1px solid #c3e6cb;
        }}
        .recommendation-box.wait {{
            background-color: #fff3cd;
            color: #856404;
            border: 1px solid #ffeeba;
        }}
        .recommendation-box.monitor {{
            background-color: #cfe2f3;
            color: #004085;
            border: 1px solid #b6d4ee;
        }}
        .footer {{
            padding: 16px 24px;
            font-size: 12px;
            color: #777777;
            text-align: center;
            border-top: 1px solid #eeeeee;
        }}
        .footer a {{
            color: #777777;
            text-decoration: none;
        }}
        .divider {{
            height: 1px;
            background-color: #eeeeee;
            margin: 16px 0;
        }}
    </style>
</head>
<body>
    <div class="email-container">
        <div class="header">
            <h1>Bus Fare Alert</h1>
        </div>
        <div class="content">
            <h2>Route Update</h2>
            {route_info}
            {fare_info}
            {recommendation_box}
            {insights}
        </div>
        <div class="footer">
            <p>This is an automated fare monitoring alert from Farelytics.</p>
            <p>© 2026 Farelytics. All rights reserved.</p>
        </div>
    </div>
</body>
</html>"""

# ===== PLAIN-TEXT EMAIL TEMPLATE =====


PLAIN_EMAIL_TEMPLATE = """Subject: Bus Fare Alert - {source} to {dest} - {change_summary}

Route: {source} -> {dest}
Journey date: {journey_date}
Operator: {operator}
Departure time: {departure_time}

Current fare: INR{current_fare}
Previous fare: INR{previous_fare}
Price change: {change_percent}%

Recommendation: {recommendation}

Reason: {reason}

---

This is an automated fare monitoring alert from Farelytics.
© 2026 Farelytics. All rights reserved.

To unsubscribe or modify alerts, please refer to your configuration.
"""

# ===== TEMPLATE RENDERING =====


def render_html_email(template_name: str, **context) -> str:
    """
    Render an HTML email template with the given context.

    Args:
        template_name: Name of the template context key
        **context: Variables to insert into the template

    Returns:
        Rendered HTML string
    """
    # Select the appropriate recommendation box class
    rec_box_class = {
        "book_now": "recommendation-box book-now",
        "wait": "recommendation-box wait",
        "monitor": "recommendation-box monitor",
    }.get(context.get("recommendation", "monitor"), "recommendation-box monitor")

    # Determine change summary for subject/heading
    change_summary = context.get("change_percent", 0)
    if change_summary < 0:
        rec_label = "Price Dropped"
    elif change_summary > 0:
        rec_label = "Price Increased"
    else:
        rec_label = "Price Stable"

    # Build route info
    route_info = f"""
        <p><strong>Route:</strong> {context.get('source', '')} → {context.get('dest', '')}</p>
        <p><strong>Journey date:</strong> {context.get('journey_date', '')}</p>
        <p><strong>Operator:</strong> {context.get('operator', '')}</p>
    """

    # Build fare info
    fare_info = f"""
        <div class="fare-details">
            <p><span>Current fare:</span> ₹{context.get('current_fare', 0):,.0f}</p>
            <p><span>Previous fare:</span> ₹{context.get('previous_fare', 0):,.0f}</p>
            <p><span>Price change:</span> {context.get('change_percent', 0):+.2f}%</p>
        </div>
    """

    # Build recommendation box
    rec_box = f"""
        <div class="{rec_box_class}">
            Recommendation: {context.get('recommendation', 'MONITOR')}
        </div>
    """

    # Build insights (from analysis)
    insights_parts = []
    if context.get("historical_average", 0) > 0:
        deviation = ((context.get("current_fare", 0) - context.get("historical_average", 0))
                     / context.get("historical_average", 0)) * 100
        if abs(deviation) > 5:
            insights_parts.append(
                f"Current fare is {abs(deviation):.1f}% {'above' if deviation > 0 else 'below'} historical average"
            )

    if context.get("trend"):
        insights_parts.append(context.get("trend"))

    insights_html = ""
    if insights_parts:
        insights_html = f"""
            <div class="divider"></div>
            <p><strong>Insights:</strong> {'. '.join(insights_parts)}</p>
        """

    # Render the full template
    rendered = HTML_EMAIL_TEMPLATE.format(
        route_info=route_info,
        fare_info=fare_info,
        recommendation_box=rec_box,
        insights=insights_html,
    )

    return rendered


def render_plain_email(template_name: str, **context) -> str:
    """
    Render a plain-text email template with the given context.

    Args:
        template_name: Name of the template context key
        **context: Variables to insert into the template

    Returns:
        Rendered plain-text string (including Subject line prefix)
    """
    # Determine change summary
    change_percent = context.get("change_percent", 0)
    if change_percent < 0:
        change_summary = f"Price dropped {abs(change_percent):.1f}%"
    elif change_percent > 0:
        change_summary = f"Price increased {change_percent:.1f}%"
    else:
        change_summary = "Price unchanged"

    # Build the plain text email with defaults for missing fields
    email_text = PLAIN_EMAIL_TEMPLATE.format(
        source=context.get("source", "Unknown"),
        dest=context.get("dest", "Unknown"),
        journey_date=context.get("journey_date", "Unknown"),
        operator=context.get("operator", "Unknown"),
        departure_time=context.get("departure_time", "--:--"),
        current_fare=context.get("current_fare", 0),
        previous_fare=context.get("previous_fare", 0),
        change_percent=change_percent,
        change_summary=change_summary,
        recommendation=context.get("recommendation", "MONITOR"),
        reason=context.get("reason", "No reason provided"),
    )

    return email_text


# ===== EMAIL TYPE SELECTOR =====


def get_email_template(
    template_type: str = "html",
    **context
) -> Dict[str, str]:
    """
    Get both HTML and plain-text email versions for a given scenario.

    Args:
        template_type: "html" or "plain" - which version to primarily return
        **context: Email context variables

    Returns:
        Dict with 'subject', 'html', and 'plain' keys
    """
    # Determine subject based on context
    rec = context.get("recommendation", "MONITOR")
    change = context.get("change_percent", 0)
    source = context.get("source", "Unknown")
    dest = context.get("dest", "Unknown")

    # Select subject template
    if rec == "BOOK NOW" and change < -10:
        subject_template_key = "fare_dropped"
    elif rec == "BOOK NOW" and change > 10:
        subject_template_key = "significant_increase"
    elif rec == "WAIT":
        subject_template_key = "wait"
    elif rec == "MONITOR":
        subject_template_key = "monitor"
    else:
        subject_template_key = "book_now"

    subject = SUBJECT_TEMPLATES.get(subject_template_key, SUBJECT_TEMPLATES["book_now"]).format(
        source=source, dest=dest
    )

    # Get both HTML and plain text versions
    html = render_html_email(subject_template_key, **context)
    plain = render_plain_email(subject_template_key, **context)

    return {
        "subject": subject,
        "html": html,
        "plain": plain,
    }