#!/usr/bin/env python3
"""
Helper script to add monitored routes to Farelytics.

Usage:
    python add_route.py "Hyderabad" "Tirupati" "2026-12-25"
    python add_route.py "Delhi" "Jaipur" "2026-12-30" --country India
    python add_route.py --list
    python add_route.py --remove "Hyderabad" "Tirupati" "2026-12-25"
"""

import os
import sys
import argparse
from datetime import datetime, timedelta


def get_supabase_client():
    """Create Supabase client from environment variables."""
    url = os.getenv('SUPABASE_URL')
    key = os.getenv('SUPABASE_ANON_KEY')

    if not url or not key:
        print("Error: SUPABASE_URL and SUPABASE_ANON_KEY must be set as environment variables")
        print("Run: export SUPABASE_URL=https://your-project.supabase.co")
        print("     export SUPABASE_ANON_KEY=your-anon-key")
        sys.exit(1)

    try:
        from supabase import create_client
        return create_client(url, key)
    except ImportError:
        print("Error: supabase package not installed. Run: pip install supabase")
        sys.exit(1)
    except Exception as e:
        print(f"Error connecting to Supabase: {e}")
        sys.exit(1)


def validate_date(date_str: str) -> str:
    """Validate and normalize date to YYYY-MM-DD."""
    try:
        # Try parsing as YYYY-MM-DD
        datetime.strptime(date_str, '%Y-%m-%d')
        return date_str
    except ValueError:
        pass

    # Try other common formats
    for fmt in ('%d-%m-%Y', '%d/%m/%Y', '%Y/%m/%d'):
        try:
            dt = datetime.strptime(date_str, fmt)
            return dt.strftime('%Y-%m-%d')
        except ValueError:
            continue

    raise ValueError(f"Invalid date format: {date_str}. Use YYYY-MM-DD")


def add_route(supabase, source: str, destination: str, journey_date: str, country: str = "India") -> bool:
    """Add or update a monitored route."""
    journey_date = validate_date(journey_date)

    # Check if already exists
    existing = supabase.table('monitored_routes').select('*').eq('source', source).eq('destination', destination).eq('journey_date', journey_date).eq('country', country).execute()

    if existing.data:
        print(f"Route already exists: {source} -> {destination} on {journey_date}")
        # Update to active in case it was deactivated
        supabase.table('monitored_routes').update({'is_active': True}).eq('id', existing.data[0]['id']).execute()
        return True

    # Insert new route
    result = supabase.table('monitored_routes').insert({
        'source': source,
        'destination': destination,
        'journey_date': journey_date,
        'country': country,
        'is_active': True
    }).execute()

    if result.data:
        print(f"Added route: {source} -> {destination} on {journey_date} ({country})")
        return True

    print(f"Failed to add route")
    return False


def remove_route(supabase, source: str, destination: str, journey_date: str, country: str = "India") -> bool:
    """Deactivate (soft delete) a monitored route."""
    journey_date = validate_date(journey_date)

    result = supabase.table('monitored_routes').update({'is_active': False}).eq('source', source).eq('destination', destination).eq('journey_date', journey_date).eq('country', country).execute()

    if result.data:
        print(f"Deactivated route: {source} -> {destination} on {journey_date}")
        return True

    print(f"Route not found: {source} -> {destination} on {journey_date}")
    return False


def list_routes(supabase, active_only: bool = True) -> None:
    """List all monitored routes."""
    query = supabase.table('monitored_routes').select('*')

    if active_only:
        query = query.eq('is_active', True)

    result = query.order('journey_date').execute()

    if not result.data:
        print("No routes found.")
        return

    print(f"\n{'ACTIVE' if active_only else 'ALL'} Routes ({len(result.data)}):")
    print("-" * 80)
    print(f"{'#':<3} {'Source':<20} {'Destination':<20} {'Date':<12} {'Country':<10} {'Active':<6}")
    print("-" * 80)

    for i, route in enumerate(result.data, 1):
        status = "Yes" if route.get('is_active') else "No"
        print(f"{i:<3} {route['source']:<20} {route['destination']:<20} {route['journey_date']:<12} {route.get('country', 'India'):<10} {status:<6}")

    print()


def main():
    parser = argparse.ArgumentParser(
        description="Manage monitored routes for Farelytics bus fare tracking",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python add_route.py "Hyderabad" "Tirupati" "2026-12-25"
  python add_route.py "Delhi" "Jaipur" "2026-12-30" --country India
  python add_route.py --list
  python add_route.py --remove "Hyderabad" "Tirupati" "2026-12-25"
  python add_route.py "Mumbai" "Pune" "tomorrow"  # Supports relative dates
        """
    )

    parser.add_argument('source', nargs='?', help='Source city (e.g., Hyderabad)')
    parser.add_argument('destination', nargs='?', help='Destination city (e.g., Tirupati)')
    parser.add_argument('journey_date', nargs='?', help='Journey date (YYYY-MM-DD or "tomorrow")')
    parser.add_argument('--country', default='India', help='Country (default: India)')
    parser.add_argument('--list', action='store_true', help='List all active routes')
    parser.add_argument('--all', action='store_true', help='List all routes (including inactive)')
    parser.add_argument('--remove', action='store_true', help='Remove/deactivate a route')

    args = parser.parse_args()

    # Handle relative dates
    if args.journey_date and args.journey_date.lower() == 'tomorrow':
        args.journey_date = (datetime.now() + timedelta(days=1)).strftime('%Y-%m-%d')
    elif args.journey_date and args.journey_date.lower() == 'today':
        args.journey_date = datetime.now().strftime('%Y-%m-%d')

    # Initialize Supabase
    supabase = get_supabase_client()

    try:
        if args.list or args.all:
            list_routes(supabase, active_only=not args.all)

        elif args.remove:
            if not all([args.source, args.destination, args.journey_date]):
                parser.error("--remove requires source, destination, and journey_date")
            remove_route(supabase, args.source, args.destination, args.journey_date, args.country)

        elif all([args.source, args.destination, args.journey_date]):
            add_route(supabase, args.source, args.destination, args.journey_date, args.country)

        else:
            parser.print_help()
            print("\nError: Provide source, destination, and journey_date OR use --list/--remove")
            sys.exit(1)

    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}")
        sys.exit(1)


if __name__ == '__main__':
    main()