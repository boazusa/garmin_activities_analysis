
import requests
import json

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


# ==================================================
# AUTHENTICATION
# ==================================================

def get_access_token():

    if not GARMIN_PERSONAL_API_KEY or GARMIN_PERSONAL_API_KEY.startswith("PASTE_"):
        raise ValueError("Please enter your Garmin API key in the script.")

    url = (
        f"{BASE_URL}/personalapitoken-service/"
        "personal-api/personal-api-key/token"
    )

    headers = {
        "Authorization": f"ApiKey {GARMIN_PERSONAL_API_KEY}",
        "Accept": "*/*"
    }

    print("Requesting Garmin access token...")

    response = requests.post(
        url,
        headers=headers,
        timeout=30
    )

    print("Authentication HTTP status:", response.status_code)

    response.raise_for_status()

    token = response.text.strip()

    if not token:
        raise ValueError("Garmin returned an empty access token.")

    print("Authentication successful!")

    return token


# ==================================================
# RETRIEVE ACTIVITIES
# ==================================================

import time

def get_activities(token, page_size=100):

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

    while True:

        params = {
            "start": start,
            "limit": page_size
        }

        print(f"Retrieving activities: start={start}, limit={page_size}")

        response = requests.get(
            url,
            headers=headers,
            params=params,
            timeout=60
        )

        print("HTTP status:", response.status_code)

        response.raise_for_status()

        page = response.json()

        if not isinstance(page, list):
            raise ValueError(
                f"Unexpected Garmin response: {type(page)}"
            )

        if not page:
            break

        all_activities.extend(page)

        print(f"Retrieved {len(all_activities)} activities so far.")

        start += len(page)

        if len(page) < page_size:
            break

        time.sleep(1)

    print(f"\nTotal activities retrieved: {len(all_activities)}")

    return all_activities


def get_activities_over_40km(activities):
    """
    Filter Garmin running activities longer than 40 km.

    Args:
        activities: List of Garmin activity dictionaries.

    Returns:
        List of matching activity dictionaries.
    """
    results = []

    for activity in activities:
        distance_m = activity.get("distance", 0) or 0

        activity_type = activity.get("activityType", {})
        activity_type_key = (
            activity_type.get("typeKey", "")
            if isinstance(activity_type, dict)
            else ""
        )

        if distance_m > 40000 and "run" in activity_type_key.lower():
            results.append(activity)

    return sorted(
        results,
        key=lambda x: x.get("startTimeLocal", ""),
        reverse=True
    )


# ==================================================
# MAIN
# ==================================================

if __name__ == "__main__":

    try:
        token = get_access_token()

        activities = get_activities(
            token=token,
            page_size=100
        )

        print(f"\nRetrieved {len(activities)} activities.")

        # Find running activities over 40 km
        long_runs = get_activities_over_40km(activities)

        print(f"\nFound {len(long_runs)} activities over 40 km:\n")

        for activity in long_runs:
            print(
                f"{activity.get('activityName')} | "
                f"{activity.get('distance', 0) / 1000:.2f} km | "
                f"ID: {activity.get('activityId')}"
            )

        # # Save all activities
        # with open(
        #     "garmin_reports/garmin_activities.json",
        #     "w",
        #     encoding="utf-8"
        # ) as file:
        #     json.dump(
        #         activities,
        #         file,
        #         indent=4,
        #         ensure_ascii=False
        #     )

        # Save only activities over 40 km
        with open(
            "garmin_reports/garmin_activities_over_40km.json",
            "w",
            encoding="utf-8"
        ) as file:
            json.dump(
                long_runs,
                file,
                indent=4,
                ensure_ascii=False
            )

        print("\nSuccessfully saved both JSON files!")

    except requests.exceptions.HTTPError as error:
        print("\nHTTP Error:", error)
        print("Response:", error.response.text[:1000])

    except requests.exceptions.RequestException as error:
        print("\nConnection Error:", error)

    except Exception as error:
        print("\nError:", error)