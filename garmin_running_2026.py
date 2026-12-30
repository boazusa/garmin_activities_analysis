
import requests
import csv
from pathlib import Path
from datetime import datetime
from collections import defaultdict


# ============================================================
# CONFIGURATION
# ============================================================

import configparser
from pathlib import Path


def load_garmin_api_key():
    """Load Garmin API key from keys/api_key.ini."""

    script_dir = Path(__file__).resolve().parent
    key_file = script_dir / "keys" / "api_key.ini"

    if not key_file.exists():
        raise FileNotFoundError(
            f"Garmin API key file not found: {key_file}"
        )

    config = configparser.ConfigParser()
    config.read(key_file, encoding="utf-8")

    section = "GARMIN_API_KEY"
    option = "GARMIN_PERSONAL_API_KEY"

    if not config.has_section(section):
        raise ValueError(f"Missing [{section}] section in api_key.ini")

    if not config.has_option(section, option):
        raise ValueError(f"Missing {option} in api_key.ini")

    api_key = config.get(section, option).strip()

    if not api_key:
        raise ValueError("Garmin API key is empty.")

    return api_key


GARMIN_PERSONAL_API_KEY = load_garmin_api_key()

BASE_URL = "https://personal.connectapi.garmin.com"

YEAR = 2024
PAGE_SIZE = 100

OUTPUT_DIR = Path("garmin_reports")


# ============================================================
# DIAGNOSTICS
# ============================================================

def diagnose_long_runs(all_activities, year):

    # print("\n" + "=" * 90)
    # print(f"DIAGNOSTIC: ACTIVITIES LONGER THAN 20 KM - {year}")
    # print("=" * 90)

    found = 0

    for activity in all_activities:

        distance = (activity.get("distance", 0) or 0) / 1000

        if distance < 20:
            continue

        date = activity.get("startTimeLocal", "")
        activity_type = activity.get("activityType", {}).get("typeKey", "")

        if not date.startswith(str(year)):
            continue

        found += 1

        print(
            f"{date} | "
            f"{distance:7.2f} km | "
            f"{activity_type:20} | "
            f"{activity.get('activityName', '')} | "
            f"Parent: {activity.get('isParent', False)}"
        )

    print("-" * 90)
    print(f"Activities found: {found}")


# ============================================================
# AUTHENTICATION
# ============================================================

def get_access_token():

    url = (
        f"{BASE_URL}/personalapitoken-service/"
        "personal-api/personal-api-key/token"
    )

    response = requests.post(
        url,
        headers={
            "Authorization": f"ApiKey {GARMIN_PERSONAL_API_KEY}",
            "Accept": "*/*"
        },
        timeout=30
    )

    response.raise_for_status()

    return response.text.strip()


# ============================================================
# DOWNLOAD ALL ACTIVITIES
# ============================================================

def get_all_activities(token):

    url = (
        f"{BASE_URL}/activitylist-service/"
        "activities/search/activities"
    )

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json"
    }

    all_activities = []
    start = 0

    print("\nDownloading Garmin activities...")

    while True:

        response = requests.get(
            url,
            headers=headers,
            params={
                "start": start,
                "limit": PAGE_SIZE
            },
            timeout=30
        )

        response.raise_for_status()

        activities = response.json()

        if not activities:
            break

        all_activities.extend(activities)

        print(f"Downloaded {len(all_activities)} activities")

        if len(activities) < PAGE_SIZE:
            break

        start += len(activities)

    print(f"\nTotal activities downloaded: {len(all_activities)}")

    return all_activities


# ============================================================
# FILTER RUNNING ACTIVITIES
# ============================================================

def filter_running_activities(activities, year):

    running = []

    for activity in activities:

        activity_type = activity.get("activityType", {})
        type_key = activity_type.get("typeKey", "")

        # Include running and its common variants
        if "running" not in type_key.lower():
            continue

        date_string = activity.get("startTimeLocal")

        if not date_string:
            continue

        activity_date = datetime.strptime(
            date_string[:10],
            "%Y-%m-%d"
        )

        if activity_date.year == year:
            running.append(activity)

    running.sort(
        key=lambda x: x.get("startTimeLocal", "")
    )

    return running


# ============================================================
# FORMAT PACE
# ============================================================

def format_pace(seconds_per_km):

    if not seconds_per_km:
        return "-"

    minutes = int(seconds_per_km // 60)
    seconds = int(seconds_per_km % 60)

    return f"{minutes}:{seconds:02d} min/km"


def format_duration(seconds):

    seconds = int(seconds)

    hours = seconds // 3600
    minutes = (seconds % 3600) // 60

    return f"{hours:02d}:{minutes:02d}"


# ============================================================
# CALCULATE STATISTICS
# ============================================================

def calculate_statistics(activities):

    total_distance = 0
    total_duration = 0
    total_elevation = 0
    total_hr_duration = 0
    weighted_hr = 0

    longest_run = None
    fastest_run = None

    monthly = defaultdict(
        lambda: {
            "distance": 0,
            "duration": 0,
            "count": 0
        }
    )

    for activity in activities:

        distance = activity.get("distance", 0) or 0
        duration = activity.get("duration", 0) or 0
        elevation = activity.get("elevationGain", 0) or 0
        avg_hr = activity.get("averageHR")

        distance_km = distance / 1000

        total_distance += distance
        total_duration += duration
        total_elevation += elevation

        if avg_hr is not None and duration > 0:
            weighted_hr += avg_hr * duration
            total_hr_duration += duration

        if distance > 0 and duration > 0:

            pace = duration / distance_km

            if fastest_run is None or pace < fastest_run["pace"]:
                fastest_run = {
                    "name": activity.get("activityName", ""),
                    "date": activity.get("startTimeLocal", "")[:10],
                    "distance": distance_km,
                    "pace": pace
                }

        if distance_km > 0:
            if longest_run is None or distance_km > longest_run["distance"]:
                longest_run = {
                    "name": activity.get("activityName", ""),
                    "date": activity.get("startTimeLocal", "")[:10],
                    "distance": distance_km
                }

        month = activity.get("startTimeLocal", "")[:7]

        monthly[month]["distance"] += distance
        monthly[month]["duration"] += duration
        monthly[month]["count"] += 1

    total_distance_km = total_distance / 1000

    average_pace = (
        total_duration / total_distance_km
        if total_distance_km > 0 else 0
    )

    average_hr = (
        weighted_hr / total_hr_duration
        if total_hr_duration > 0 else 0
    )

    print("\nDEBUG - Longest run calculation:")
    print(longest_run)

    return {
        "count": len(activities),
        "distance_km": total_distance_km,
        "duration": total_duration,
        "average_pace": average_pace,
        "average_hr": average_hr,
        "elevation": total_elevation,
        "longest_run": longest_run,
        "fastest_run": fastest_run,
        "monthly": monthly
    }


# ============================================================
# PRINT ANNUAL REPORT
# ============================================================

def print_report(stats, year):

    print("\n" + "=" * 55)
    print(f"          GARMIN RUNNING REPORT - {year}")
    print("=" * 55)

    print(f"\nNumber of runs:       {stats['count']}")
    print(f"Total distance:       {stats['distance_km']:.2f} km")
    print(f"Total running time:   {format_duration(stats['duration'])}")
    print(f"Average pace:         {format_pace(stats['average_pace'])}")

    if stats["average_hr"]:
        print(f"Average heart rate:   {stats['average_hr']:.1f} bpm")

    print(f"Total elevation gain: {stats['elevation']:.0f} m")

    if stats["longest_run"]:
        run = stats["longest_run"]

        print("\nLongest run:")
        print(f"  {run['date']} - {run['distance']:.2f} km")

    if stats["fastest_run"]:
        run = stats["fastest_run"]

        print("\nFastest average pace:")
        print(f"  {run['date']} - {run['distance']:.2f} km")
        print(f"  {format_pace(run['pace'])}")

    print("\nMONTHLY SUMMARY")
    print("-" * 55)
    print(f"{'Month':<12}{'Runs':>8}{'Distance':>15}")

    for month, data in sorted(stats["monthly"].items()):

        print(
            f"{month:<12}"
            f"{data['count']:>8}"
            f"{data['distance'] / 1000:>12.2f} km"
        )

    print("=" * 55)


# ============================================================
# EXPORT CSV
# ============================================================

def export_csv(activities, year):

    OUTPUT_DIR.mkdir(exist_ok=True)

    filename = OUTPUT_DIR / f"garmin_running_{year}.csv"

    columns = [
        "date",
        "activity_name",
        "distance_km",
        "duration_minutes",
        "pace_min_km",
        "average_hr",
        "max_hr",
        "elevation_gain",
        "calories",
        "average_cadence",
        "vo2_max"
    ]

    with open(filename, "w", newline="", encoding="utf-8-sig") as file:

        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for activity in activities:

            distance = activity.get("distance", 0) or 0
            duration = activity.get("duration", 0) or 0

            distance_km = distance / 1000

            pace = (
                duration / distance_km
                if distance_km > 0 else 0
            )

            writer.writerow({
                "date": activity.get("startTimeLocal", ""),
                "activity_name": activity.get("activityName", ""),
                "distance_km": round(distance_km, 3),
                "duration_minutes": round(duration / 60, 2),
                "pace_min_km": format_pace(pace),
                "average_hr": activity.get("averageHR", ""),
                "max_hr": activity.get("maxHR", ""),
                "elevation_gain": activity.get("elevationGain", ""),
                "calories": activity.get("calories", ""),
                "average_cadence": activity.get(
                    "averageRunningCadenceInStepsPerMinute", ""
                ),
                "vo2_max": activity.get("vO2MaxValue", "")
            })

    print(f"\nCSV exported: {filename.resolve()}")


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":

    try:

        print("Connecting to Garmin...")

        token = get_access_token()

        print("Authentication successful!")

        all_activities = get_all_activities(token)

        # Diagnose activities longer than 20 km
        diagnose_long_runs(all_activities, YEAR)

        running_activities = filter_running_activities(
            all_activities,
            YEAR
        )

        print(f"\nRunning activities in {YEAR}: {len(running_activities)}")

        stats = calculate_statistics(running_activities)

        print_report(stats, YEAR)

        export_csv(running_activities, YEAR)

    except requests.exceptions.RequestException as error:

        print("\nGarmin API error:", error)

        if error.response is not None:
            print(error.response.text[:1000])

    except Exception as error:

        print("\nError:", error)
        raise
