
import csv
import os
import requests

from pathlib import Path
from datetime import datetime
from collections import defaultdict

import configparser
from pathlib import Path

# ============================================================
# GARMIN RUNNING ANALYSIS
# Version: 2.0
# Python: 3.9+
# ============================================================


# ==================================================
# CONFIGURATION
# ==================================================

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

PAGE_SIZE = 100

OUTPUT_DIR = Path("garmin_reports")

# ==================================================
# IMPORT SETTINGS
# ==================================================

# True  = Import only new activities (append mode)
# False = Rebuild the CSV from scratch (overwrite mode)

IMPORT_ONLY_NEW_ACTIVITIES = True

# ========================= API CLIENT =======================

class GarminClient:

    def __init__(self, api_key):

        self.api_key = api_key
        self.session = requests.Session()
        self.token = None

    def authenticate(self):

        if not self.api_key or self.api_key.startswith("PASTE_"):
            raise ValueError("Please configure your Garmin API key.")

        url = (
            f"{BASE_URL}/personalapitoken-service/"
            "personal-api/personal-api-key/token"
        )

        max_retries = 5

        for attempt in range(1, max_retries + 1):

            try:

                print(
                    f"\nGarmin authentication "
                    f"(attempt {attempt}/{max_retries})..."
                )

                response = self.session.post(
                    url,
                    headers={
                        "Authorization": f"ApiKey {self.api_key}",
                        "Accept": "*/*"
                    },
                    timeout=60
                )

                response.raise_for_status()

                self.token = response.text.strip()

                if not self.token:
                    raise ValueError(
                        "Garmin returned an empty access token."
                    )

                self.session.headers.update({
                    "Authorization": f"Bearer {self.token}",
                    "Accept": "application/json"
                })

                print("Garmin authentication successful.")

                return

            except requests.exceptions.HTTPError as error:

                status_code = (
                    error.response.status_code
                    if error.response is not None else None
                )

                if status_code not in (500, 502, 503, 504):
                    raise

                if attempt == max_retries:
                    raise

                wait_seconds = attempt * 10

                print(
                    f"Garmin server error: {status_code}. "
                    f"Retrying in {wait_seconds} seconds..."
                )

                import time
                time.sleep(wait_seconds)

            except requests.exceptions.Timeout:

                if attempt == max_retries:
                    raise

                wait_seconds = attempt * 10

                print(
                    f"Authentication timeout. "
                    f"Retrying in {wait_seconds} seconds..."
                )

                import time
                time.sleep(wait_seconds)

    def get_all_activities(self):

        if not self.token:
            raise RuntimeError("Authenticate before retrieving activities.")

        url = (
            f"{BASE_URL}/activitylist-service/"
            "activities/search/activities"
        )

        activities_by_id = {}
        start = 0

        print("\nDownloading Garmin activities...")

        while True:

            response = self.session.get(
                url,
                params={
                    "start": start,
                    "limit": PAGE_SIZE
                },
                timeout=60
            )

            response.raise_for_status()

            page = response.json()

            if not isinstance(page, list):
                raise ValueError("Unexpected Garmin API response format.")

            if not page:
                break

            for activity in page:

                activity_id = activity.get("activityId")

                if activity_id is not None:
                    activities_by_id[activity_id] = activity

            start += len(page)

            print(
                f"Downloaded {start} records "
                f"({len(activities_by_id)} unique activities)"
            )

            if len(page) < PAGE_SIZE:
                break

        activities = list(activities_by_id.values())

        print(
            f"\nTotal unique activities downloaded: {len(activities)}"
        )

        return activities


# ========================= DATA PROCESSING ==================

def is_running_activity(activity):

    activity_type = activity.get("activityType") or {}

    type_key = str(activity_type.get("typeKey", "")).lower()

    # Includes common running variants such as:
    # running, trail_running, treadmill_running, virtual_run.

    return "run" in type_key


def parse_activity_date(activity):

    date_string = activity.get("startTimeLocal")

    if not date_string:
        return None

    try:
        return datetime.strptime(
            date_string[:10],
            "%Y-%m-%d"
        )

    except ValueError:
        return None


def get_number(activity, key):

    value = activity.get(key)

    if value is None:
        return None

    try:
        return float(value)

    except (ValueError, TypeError):
        return None


def format_duration(seconds):

    if seconds is None:
        return ""

    seconds = max(0, int(round(seconds)))

    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    remaining_seconds = seconds % 60

    return f"{hours:02d}:{minutes:02d}:{remaining_seconds:02d}"


def format_decimal(value):

    if value is None:
        return ""

    return f"{value:.3f}"


def format_pace(seconds_per_km):

    if seconds_per_km is None or seconds_per_km <= 0:
        return ""

    total_seconds = int(round(seconds_per_km))

    minutes = total_seconds // 60
    seconds = total_seconds % 60

    return f"{minutes}:{seconds:02d}"


def prepare_running_activities(all_activities):

    running = []

    for activity in all_activities:

        if not is_running_activity(activity):
            continue

        activity_date = parse_activity_date(activity)

        if activity_date is None:
            continue

        distance = get_number(activity, "distance")

        if distance is None or distance <= 0:
            continue

        activity["_parsed_date"] = activity_date

        running.append(activity)

    running.sort(
        key=lambda x: x["_parsed_date"]
    )

    return running


# ========================= STATISTICS ======================

def calculate_statistics(activities):

    stats = {
        "count": 0,
        "distance": 0.0,
        "duration": 0.0,
        "elevation": 0.0,
        "hr_weighted": 0.0,
        "hr_duration": 0.0,
        "longest_run": None,
        "fastest_run": None
    }

    for activity in activities:

        distance = get_number(activity, "distance") or 0
        duration = get_number(activity, "duration") or 0
        elevation = get_number(activity, "elevationGain") or 0

        distance_km = distance / 1000

        stats["count"] += 1
        stats["distance"] += distance
        stats["duration"] += duration
        stats["elevation"] += elevation

        # Weighted average heart rate

        avg_hr = get_number(activity, "averageHR")

        if avg_hr is not None and duration > 0:

            stats["hr_weighted"] += avg_hr * duration
            stats["hr_duration"] += duration

        # Longest run
        # IMPORTANT: Compare kilometers with kilometers.

        longest = stats["longest_run"]

        if longest is None or distance_km > longest["distance_km"]:

            stats["longest_run"] = {
                "date": activity["_parsed_date"].strftime("%Y-%m-%d"),
                "name": activity.get("activityName", ""),
                "distance_km": distance_km
            }

        # Fastest average pace

        if duration > 0:

            pace = duration / distance_km

            fastest = stats["fastest_run"]

            if fastest is None or pace < fastest["pace"]:

                stats["fastest_run"] = {
                    "date": activity["_parsed_date"].strftime("%Y-%m-%d"),
                    "distance_km": distance_km,
                    "pace": pace
                }

    distance_km = stats["distance"] / 1000

    stats["distance_km"] = distance_km

    stats["average_pace"] = (
        stats["duration"] / distance_km
        if distance_km > 0 else None
    )

    stats["average_hr"] = (
        stats["hr_weighted"] / stats["hr_duration"]
        if stats["hr_duration"] > 0 else None
    )

    return stats


# ========================= GROUPING =========================

def group_by_year(activities):

    groups = defaultdict(list)

    for activity in activities:

        year = activity["_parsed_date"].year

        groups[year].append(activity)

    return dict(sorted(groups.items()))


def group_by_month(activities):

    groups = defaultdict(list)

    for activity in activities:

        month = activity["_parsed_date"].strftime("%Y-%m")

        groups[month].append(activity)

    return dict(sorted(groups.items()))


# ========================= CSV EXPORT =======================

def export_activities_csv(activities):

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    filename = OUTPUT_DIR / "garmin_all_running_activities.csv"

    # --------------------------------------------------
    # Determine import mode
    # --------------------------------------------------

    incremental_mode = (
        IMPORT_ONLY_NEW_ACTIVITIES
        and filename.exists()
    )

    existing_ids = set()

    if incremental_mode:

        print("\nIncremental import mode enabled.")
        print("Reading existing activities...")

        with open(
            filename,
            "r",
            newline="",
            encoding="utf-8-sig"
        ) as file:

            reader = csv.DictReader(file)

            for row in reader:

                activity_id = str(
                    row.get("activity_id", "")
                ).strip()

                if activity_id:
                    existing_ids.add(activity_id)

        print(
            f"Existing activities in CSV: {len(existing_ids)}"
        )

    else:

        if IMPORT_ONLY_NEW_ACTIVITIES and not filename.exists():

            print(
                "\nExisting CSV not found. "
                "Switching to full import."
            )

        else:

            print("\nFull import mode enabled.")

        existing_ids = set()

    # --------------------------------------------------
    # Prepare activities for export
    # --------------------------------------------------

    new_activities = []

    processed_ids = set()

    for activity in activities:

        activity_id = str(
            activity.get("activityId", "")
        ).strip()

        if not activity_id:
            continue

        # Skip activities already in the CSV
        if activity_id in existing_ids:
            continue

        # Prevent duplicates within the current import
        if activity_id in processed_ids:
            continue

        processed_ids.add(activity_id)

        new_activities.append(activity)

    print(f"New activities to import: {len(new_activities)}")

    # --------------------------------------------------
    # CSV columns
    # --------------------------------------------------

    columns = [
        "activity_id",
        "date",
        "activity_name",
        "activity_type",
        "distance_km",
        "duration_minutes",
        "pace_min_km",
        "average_hr",
        "max_hr",
        "elevation_gain",
        "average_cadence",
        "max_cadence",
        "vo2_max",
        "calories",
        "steps",
        "aerobic_training_effect",
        "anaerobic_training_effect",
        "fastestSplit_5000",
        "fastestSplit_10000",
        "fastestSplit_21098",
        "fastestSplit_42195"
    ]

    # Append in incremental mode, otherwise overwrite
    file_mode = "a" if incremental_mode else "w"

    with open(
        filename,
        file_mode,
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=columns
        )

        # Write header only for a new/full CSV
        if not incremental_mode:
            writer.writeheader()

        for activity in new_activities:

            distance = get_number(activity, "distance") or 0
            duration = get_number(activity, "duration") or 0

            distance_km = distance / 1000

            pace = (
                duration / distance_km
                if distance_km > 0 else None
            )

            writer.writerow({

                "activity_id": activity.get("activityId", ""),

                "date": activity["_parsed_date"].strftime("%Y-%m-%d"),

                "activity_name": activity.get("activityName", ""),

                "activity_type": (
                    activity.get("activityType") or {}
                ).get("typeKey", ""),

                "distance_km": format_decimal(distance_km),

                "duration_minutes": format_duration(duration),

                "pace_min_km": format_pace(pace),

                "average_hr": format_decimal(
                    get_number(activity, "averageHR")
                ),

                "max_hr": format_decimal(
                    get_number(activity, "maxHR")
                ),

                "elevation_gain": format_decimal(
                    get_number(activity, "elevationGain")
                ),

                "average_cadence": format_decimal(
                    get_number(
                        activity,
                        "averageRunningCadenceInStepsPerMinute"
                    )
                ),

                "max_cadence": format_decimal(
                    get_number(
                        activity,
                        "maxRunningCadenceInStepsPerMinute"
                    )
                ),

                "vo2_max": format_decimal(
                    get_number(activity, "vO2MaxValue")
                ),

                "calories": format_decimal(
                    get_number(activity, "calories")
                ),

                "steps": activity.get("steps", ""),

                "aerobic_training_effect": format_decimal(
                    get_number(activity, "aerobicTrainingEffect")
                ),

                "anaerobic_training_effect": format_decimal(
                    get_number(activity, "anaerobicTrainingEffect")
                ),

                "fastestSplit_5000": (
                    get_number(activity, "fastestSplit_5000") or 0
                ),

                "fastestSplit_10000": (
                    get_number(activity, "fastestSplit_10000") or 0
                ),

                "fastestSplit_21098": (
                    get_number(activity, "fastestSplit_21098") or 0
                ),

                "fastestSplit_42195": (
                    get_number(activity, "fastestSplit_42195") or 0
                )
            })

    # --------------------------------------------------
    # Results
    # --------------------------------------------------

    if incremental_mode:

        print(
            f"\nIncremental import completed."
            f"\nExisting activities preserved: {len(existing_ids)}"
            f"\nNew activities added: {len(new_activities)}"
        )

    else:

        print(
            f"\nFull import completed."
            f"\nActivities exported: {len(new_activities)}"
        )

    print(f"\nActivities CSV: {filename.resolve()}")


def export_summary_csv(data, filename, columns):

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    filepath = OUTPUT_DIR / filename

    with open(
        filepath,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=columns
        )

        writer.writeheader()
        writer.writerows(data)

    print(f"Summary CSV: {filepath.resolve()}")


# ========================= ANNUAL REPORT ====================

def create_annual_summary(activities):

    annual_data = []

    yearly_groups = group_by_year(activities)

    print("\n" + "=" * 85)
    print("                    ANNUAL RUNNING SUMMARY")
    print("=" * 85)

    print(
        f"{'Year':<8}"
        f"{'Runs':>8}"
        f"{'Distance':>15}"
        f"{'Duration':>15}"
        f"{'Avg Pace':>13}"
        f"{'Avg HR':>10}"
    )

    for year, year_activities in yearly_groups.items():

        stats = calculate_statistics(year_activities)

        print(
            f"{year:<8}"
            f"{stats['count']:>8}"
            f"{stats['distance_km']:>12.2f} km"
            f"{format_duration(stats['duration']):>15}"
            f"{format_pace(stats['average_pace']):>13}"
            f"{stats['average_hr'] if stats['average_hr'] is not None else 0:>10.1f}"
        )

        annual_data.append({

            "year": year,
            "runs": stats["count"],
            "distance_km": format_decimal(stats["distance_km"]),
            "duration_hh_mm_ss": format_duration(stats["duration"]),
            "average_pace": format_pace(stats["average_pace"]),
            "average_hr": format_decimal(stats["average_hr"]),
            "elevation_gain": format_decimal(stats["elevation"]),

            "longest_run_km": format_decimal(
                stats["longest_run"]["distance_km"]
                if stats["longest_run"] else None
            )
        })

        longest = stats["longest_run"]

        if longest:
            print(
                f"         Longest run: "
                f"{longest['distance_km']:.2f} km "
                f"({longest['date']})"
            )

    export_summary_csv(
        annual_data,
        "garmin_annual_summary.csv",
        [
            "year",
            "runs",
            "distance_km",
            "duration_hh_mm_ss",
            "average_pace",
            "average_hr",
            "elevation_gain",
            "longest_run_km"
        ]
    )


# ========================= MONTHLY REPORT ===================

def create_monthly_summary(activities):

    monthly_data = []

    monthly_groups = group_by_month(activities)

    print("\n" + "=" * 65)
    print("                    MONTHLY SUMMARY")
    print("=" * 65)

    print(
        f"{'Month':<12}"
        f"{'Runs':>8}"
        f"{'Distance':>15}"
        f"{'Duration':>15}"
    )

    for month, month_activities in monthly_groups.items():

        stats = calculate_statistics(month_activities)

        print(
            f"{month:<12}"
            f"{stats['count']:>8}"
            f"{stats['distance_km']:>12.2f} km"
            f"{format_duration(stats['duration']):>15}"
        )

        monthly_data.append({

            "month": month,
            "runs": stats["count"],
            "distance_km": format_decimal(stats["distance_km"]),
            "duration_hh_mm_ss": format_duration(stats["duration"]),
            "average_pace": format_pace(stats["average_pace"]),
            "average_hr": format_decimal(stats["average_hr"]),
            "elevation_gain": format_decimal(stats["elevation"])
        })

    export_summary_csv(
        monthly_data,
        "garmin_monthly_summary.csv",
        [
            "month",
            "runs",
            "distance_km",
            "duration_hh_mm_ss",
            "average_pace",
            "average_hr",
            "elevation_gain"
        ]
    )


# ========================= ALL-TIME REPORT ==================

def print_all_time_report(activities):

    stats = calculate_statistics(activities)

    print("\n" + "=" * 65)
    print("                 ALL-TIME RUNNING STATISTICS")
    print("=" * 65)

    print(f"Total runs:          {stats['count']}")
    print(f"Total distance:      {stats['distance_km']:.2f} km")
    print(f"Total duration:      {format_duration(stats['duration'])}")
    print(f"Average pace:        {format_pace(stats['average_pace'])}")
    print(f"Average HR:          {stats['average_hr']:.1f}" if stats["average_hr"] is not None else "Average HR:          N/A")
    print(f"Elevation gain:      {stats['elevation']:.3f} m")

    longest = stats["longest_run"]

    if longest:

        print("\nLongest run:")
        print(f"  {longest['distance_km']:.2f} km")
        print(f"  {longest['date']}")
        print(f"  {longest['name']}")

    fastest = stats["fastest_run"]

    if fastest:

        print("\nFastest average pace:")
        print(f"  {format_pace(fastest['pace'])} min/km")
        print(f"  {fastest['date']}")
        print(f"  Distance: {fastest['distance_km']:.2f} km")

    print("=" * 65)


# ========================= MAIN =============================

def main():

    print("\nGARMIN RUNNING ANALYSIS")
    print("Version 2.0")
    print("-" * 50)

    client = GarminClient(GARMIN_PERSONAL_API_KEY)

    client.authenticate()

    all_activities = client.get_all_activities()

    running_activities = prepare_running_activities(
        all_activities
    )

    if not running_activities:

        print("\nNo running activities found.")
        return

    print(
        f"\nRunning activities found: "
        f"{len(running_activities)}"
    )

    years = group_by_year(running_activities)

    print(
        f"Years covered: "
        f"{min(years)} - {max(years)}"
    )

    # Export all running activities
    export_activities_csv(running_activities)

    # All-time statistics
    print_all_time_report(running_activities)

    # Annual statistics
    create_annual_summary(running_activities)

    # Monthly statistics
    create_monthly_summary(running_activities)

    print("\nAnalysis completed successfully!")


if __name__ == "__main__":

    try:
        main()

    except requests.exceptions.RequestException as error:

        print("\nGarmin API connection error:", error)

        if error.response is not None:
            print("Response:", error.response.text[:1000])

    except Exception as error:

        print("\nApplication error:", error)
        raise
