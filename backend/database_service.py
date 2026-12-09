
import pandas as pd
from pathlib import Path
from datetime import datetime, date


# -----------------------------------------
# DATABASE CONFIGURATION
# -----------------------------------------

BASE_DIR = Path(__file__).resolve().parent

# Primary dataset — merged master produced by backend/data/build_master.py.
# Falls back to the original dataset if the master file has not yet been built.
_MASTER_PATH = BASE_DIR / "data" / "tripwise_master_attractions.xlsx"
_LEGACY_PATH = BASE_DIR / "data" / "indian_attractions.xlsx"

EXCEL_PATH = _MASTER_PATH if _MASTER_PATH.exists() else _LEGACY_PATH

SHEET_NAME = "TripWise_Attractions"


# -----------------------------------------
# LOAD EXCEL DATABASE
# -----------------------------------------

def load_attractions():

    if not EXCEL_PATH.exists():
        raise FileNotFoundError(
            f"Attractions database not found: {EXCEL_PATH}"
        )

    df = pd.read_excel(
        EXCEL_PATH,
        sheet_name=SHEET_NAME
    )

    df.columns = [
        str(column).strip().lower()
        for column in df.columns
    ]

    # Remove rows without attraction names.
    df = df.dropna(
        subset=["attraction_name"]
    )

    # Clean text columns.
    for column in df.select_dtypes(
        include=["object"]
    ).columns:

        df[column] = df[column].apply(
            lambda value: (
                str(value).strip()
                if pd.notna(value)
                else ""
            )
        )

    # Convert numerical columns.
    numeric_columns = [
        "visiting_duration_hours",
        "entrance_fee_inr",
        "google_rating",
        "latitude",
        "longitude"
    ]

    for column in numeric_columns:

        if column in df.columns:
            df[column] = pd.to_numeric(
                df[column],
                errors="coerce"
            )

    return df


# -----------------------------------------
# NORMALIZE ATTRACTION DATA
# -----------------------------------------

def normalize_attraction(row):

    return {
        "id": row.get("attraction_id"),
        "name": row.get("attraction_name", ""),
        "state": row.get("state", ""),
        "city": row.get("city", ""),
        "zone": row.get("zone", ""),
        "category": row.get("attraction_type", ""),
        "description": row.get("description", ""),
        "duration_hours": row.get(
            "visiting_duration_hours"
        ),
        "entry_cost_per_person": row.get(
            "entrance_fee_inr"
        ),
        "rating": row.get("google_rating"),
        "best_visit_time": row.get(
            "best_visit_time", "All"
        ),
        "weekly_off_day": row.get(
            "weekly_off_day", ""
        ),
        "weekly_off_status": row.get(
            "weekly_off_status", ""
        ),
        "interests": [
            tag.strip()
            for tag in str(
                row.get("derived_interest_tags", "")
            ).split(",")
            if tag.strip()
        ],
        "companions": row.get(
            "companion_suitability", ""
        ),
        "seasonal_suitability": row.get(
            "seasonal_suitability", ""
        ),
        "latitude": row.get("latitude"),
        "longitude": row.get("longitude")
    }


# -----------------------------------------
# DATE CONVERSION
# -----------------------------------------

def convert_date(visit_date):

    if not visit_date:
        return None

    if isinstance(visit_date, datetime):
        return visit_date.date()

    if isinstance(visit_date, date):
        return visit_date

    return datetime.strptime(
        str(visit_date),
        "%Y-%m-%d"
    ).date()


# -----------------------------------------
# FILTER WEEKLY CLOSING DAYS
# -----------------------------------------

def is_available_on_date(attraction, visit_date):

    if not visit_date:
        return True

    weekly_off = str(
        attraction.get("weekly_off_day", "")
    ).strip()

    # Unknown weekly off means do not exclude.
    if not weekly_off:
        return True

    if weekly_off.lower() in [
        "nan",
        "none",
        "not provided",
        "not provided in source"
    ]:
        return True

    weekday = visit_date.strftime("%A")

    return weekly_off.lower() != weekday.lower()


# -----------------------------------------
# GET FILTERED ATTRACTIONS
# -----------------------------------------

def get_attractions(
    city=None,
    state=None,
    interests=None,
    companion=None,
    max_budget=None,
    visit_date=None,
    limit=None
):

    df = load_attractions()

    results = []

    visit_date = convert_date(visit_date)

    interests = interests or []

    for _, row in df.iterrows():

        attraction = normalize_attraction(row)

        # City filter.
        if city and attraction["city"].lower() != city.lower():
            continue

        # State filter.
        if state and attraction["state"].lower() != state.lower():
            continue

        # Interest filter.
        if interests:

            attraction_tags = [
                tag.lower()
                for tag in attraction["interests"]
            ]

            if not any(
                interest.lower() in attraction_tags
                for interest in interests
            ):
                continue

        # Budget filter.
        fee = attraction["entry_cost_per_person"]

        if max_budget is not None:

            if pd.notna(fee) and fee > max_budget:
                continue

        # Date and weekly closing filter.
        if not is_available_on_date(
            attraction,
            visit_date
        ):
            continue

        # Companion suitability:
        # Do not exclude attractions when suitability
        # is missing from the source dataset.

        results.append(attraction)

    if limit is not None:
        results = results[:limit]

    return results


# -----------------------------------------
# DATABASE STATISTICS
# -----------------------------------------

def get_database_stats():

    df = load_attractions()

    return {
        "total_attractions": len(df),
        "total_states": df["state"].nunique(),
        "total_cities": df["city"].nunique(),
        "categories": sorted(
            df["attraction_type"]
            .dropna()
            .unique()
            .tolist()
        )
    }


# -----------------------------------------
# DATABASE TEST
# -----------------------------------------

if __name__ == "__main__":

    print("\nTRIPWISE DATABASE TEST")

    stats = get_database_stats()

    print("\nDatabase Statistics:")
    print(stats)

    print("\nSample Attractions:")

    attractions = get_attractions(
        state="Karnataka",
        limit=5
    )

    for attraction in attractions:

        print(
            attraction["name"],
            "|",
            attraction["city"],
            "| ₹",
            attraction["entry_cost_per_person"]
        )

    print("\nDatabase loaded successfully!")
