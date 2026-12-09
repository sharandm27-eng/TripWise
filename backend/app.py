import logging

from flask import Flask, render_template, request, jsonify
from datetime import datetime, date, timedelta
import math
import pandas as pd

from database_service import load_attractions
from services.itinerary_service import generate_itinerary
from services.orchestrate_service import (
    generate_orchestrate_itinerary,
    test_orchestrate_connection,
)
# granite_service is NOT imported for itinerary generation.
# It is imported lazily only by /api/test-granite for the legacy health check.

app = Flask(__name__)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)


@app.route("/")
def home():
    return render_template("index.html")


def clean_json_values(value):
    """Convert pandas/numpy values and NaN/Infinity into JSON-safe values."""
    if isinstance(value, dict):
        return {key: clean_json_values(item) for key, item in value.items()}

    if isinstance(value, list):
        return [clean_json_values(item) for item in value]

    if value is None:
        return None

    if isinstance(value, float):
        return value if math.isfinite(value) else None

    if hasattr(value, "item"):
        try:
            return clean_json_values(value.item())
        except (ValueError, TypeError):
            pass

    return value


def safe_text(value):
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text.lower() in ("nan", "none", "null") else text


def safe_float(value, default=None):
    try:
        number = float(value)
        return number if math.isfinite(number) else default
    except (TypeError, ValueError):
        return default


def attraction_to_dict(row):
    """Convert one Excel row into the public attraction format."""
    attraction_id = safe_text(row.get("attraction_id"))
    return {
        "id": attraction_id,
        "name": safe_text(row.get("attraction_name")),
        "city": safe_text(row.get("city")),
        "state": safe_text(row.get("state")),
        "category": safe_text(row.get("attraction_type")) or "Attraction",
        "description": safe_text(row.get("description")),
        "duration_hours": safe_float(row.get("visiting_duration_hours"), 2),
        "entry_cost_per_person": safe_float(row.get("entrance_fee_inr"), None),
        "rating": safe_float(row.get("google_rating"), None),
        "best_visit_time": safe_text(row.get("best_visit_time")) or "All",
        "source": "database"
    }


@app.route("/api/destinations", methods=["GET"])
def get_destinations():
    try:
        df = load_attractions()

        cities = (
            df["city"].dropna().astype(str).str.strip()
            if "city" in df.columns else pd.Series(dtype=str)
        )
        states = (
            df["state"].dropna().astype(str).str.strip()
            if "state" in df.columns else pd.Series(dtype=str)
        )

        cities = [x for x in cities.unique().tolist() if x and x.lower() != "nan"]
        states = [x for x in states.unique().tolist() if x and x.lower() != "nan"]

        destinations = sorted(set(cities + states), key=str.lower)

        return jsonify({
            "success": True,
            "destinations": destinations,
            "total_destinations": len(destinations),
            "total_cities": len(cities),
            "total_states": len(states)
        })
    except Exception:
        app.logger.exception("Unable to load destinations.")
        return jsonify({"success": False, "message": "Unable to load destinations."}), 500


@app.route("/api/attractions", methods=["GET"])
def search_attractions():
    """
    Search the attractions database for the Add Place feature.

    Query parameters
    ----------------
    q        : Free-text search (name, city, state, category).
    city     : When provided, restrict results to this city (case-insensitive).
    state    : When provided, restrict results to this state (case-insensitive).
    scope    : 'local' (default) = apply city/state filter;
               'all'            = ignore city/state, search full database.

    The dataset has no GPS coordinates, so nearby-city expansion based on
    distance is not available. The 'local' scope is a strict city/state match.
    """
    try:
        query      = safe_text(request.args.get("q",     "")).casefold()
        city_param = safe_text(request.args.get("city",  ""))
        state_param= safe_text(request.args.get("state", ""))
        scope      = safe_text(request.args.get("scope", "local")).lower()

        df = load_attractions()

        required = ["attraction_id", "attraction_name"]
        missing = [column for column in required if column not in df.columns]
        if missing:
            raise ValueError(f"Excel database is missing columns: {', '.join(missing)}")

        results = []
        for _, row in df.iterrows():
            item = attraction_to_dict(row)
            if not item["id"] or not item["name"]:
                continue

            # Destination-aware filter (only applied in 'local' scope).
            if scope == "local" and (city_param or state_param):
                city_match  = (not city_param  or item["city"].casefold()  == city_param.casefold())
                state_match = (not state_param or item["state"].casefold() == state_param.casefold())
                if not (city_match and state_match):
                    continue

            searchable = " ".join([
                item["name"], item["city"], item["state"], item["category"]
            ]).casefold()

            if query and query not in searchable:
                continue

            results.append(item)

        results.sort(key=lambda item: (
            item["state"].casefold(),
            item["city"].casefold(),
            item["name"].casefold()
        ))

        return jsonify({
            "success": True,
            "count": len(results),
            "scope": scope,
            "destination_city": city_param,
            "destination_state": state_param,
            "attractions": clean_json_values(results)
        })
    except Exception:
        app.logger.exception("Attraction search failed.")
        return jsonify({
            "success": False,
            "message": "Unable to search the attractions database."
        }), 500


def validate_dates(start_date, end_date):
    if not start_date or not end_date:
        raise ValueError("Please select both start date and end date.")

    try:
        parsed_start = datetime.strptime(start_date, "%Y-%m-%d").date()
        parsed_end = datetime.strptime(end_date, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        raise ValueError("Please select valid travel dates.")

    if parsed_start < date.today():
        raise ValueError("Travel start date cannot be in the past.")

    if parsed_end < parsed_start:
        raise ValueError("End date cannot be before start date.")

    duration = (parsed_end - parsed_start).days + 1
    if not 1 <= duration <= 30:
        raise ValueError("Trip duration must be between 1 and 30 days.")

    return parsed_start, parsed_end, duration


@app.route("/api/plan", methods=["POST"])
def create_plan():
    try:
        data = request.get_json(silent=True) or {}

        destination = data.get("destination", "")
        companion = data.get("companion", "")
        travellers = int(data.get("travellers", 0))
        budget = float(data.get("budget", 0))
        interests = data.get("interests", [])
        start_date = data.get("start_date", "")
        end_date = data.get("end_date", "")

        if not isinstance(destination, str) or not destination.strip():
            return jsonify({"success": False, "message": "Please select a destination."}), 400

        destination = destination.strip()
        parsed_start, parsed_end, days = validate_dates(start_date, end_date)

        if not isinstance(interests, list) or not all(isinstance(x, str) for x in interests):
            return jsonify({"success": False, "message": "Invalid interest selection."}), 400

        if travellers < 1 or travellers > 100:
            return jsonify({"success": False, "message": "Enter between 1 and 100 travellers."}), 400

        if not math.isfinite(budget) or budget < 0:
            return jsonify({"success": False, "message": "Please enter a valid budget."}), 400

        if companion not in ["Friends", "Family", "Couple", "Solo"]:
            return jsonify({"success": False, "message": "Invalid travel companion selection."}), 400

        try:
            app.logger.info(
                "Requesting Orchestrate itinerary: destination=%s days=%d travellers=%d",
                destination, days, travellers
            )
            result = generate_orchestrate_itinerary(
                destination=destination,
                days=days,
                companion=companion,
                travellers=travellers,
                interests=interests,
                budget=budget,
                start_date=parsed_start.isoformat()
            )
            app.logger.info(
                "Orchestrate itinerary complete: destination=%s days=%d activities=%d",
                destination, days, result.get("total_recommended_attractions", "?")
            )
            result["generated_by"] = "IBM watsonx Orchestrate"

        except Exception as orchestrate_error:
            error_type = type(orchestrate_error).__name__
            app.logger.warning(
                "IBM watsonx Orchestrate unavailable (%s: %s). "
                "Falling back to rule-based engine.",
                error_type,
                orchestrate_error
            )
            result = generate_itinerary(
                destination=destination,
                days=days,
                companion=companion,
                travellers=travellers,
                interests=interests,
                budget=budget
            )
            result["generated_by"] = "Rule-Based Fallback Engine"

        result["start_date"] = parsed_start.isoformat()
        result["end_date"] = parsed_end.isoformat()
        result["duration_days"] = days
        result["travellers"] = travellers
        result["total_budget"] = budget
        result["budget_per_person"] = budget / travellers

        if isinstance(result.get("itinerary"), list):
            for day_plan in result["itinerary"]:
                if isinstance(day_plan, dict):
                    day_number = int(day_plan.get("day", 1))
                    day_date = parsed_start + timedelta(days=day_number - 1)
                    day_plan["date"] = day_date.isoformat()

                    # Normalize missing/old activity fields for the editor.
                    day_plan.setdefault("activities", [])
                    day_plan.setdefault("total_hours", 0)

        result = clean_json_values(result)
        status_code = 200 if result.get("success") else 400
        return jsonify(result), status_code

    except (ValueError, TypeError) as error:
        return jsonify({
            "success": False,
            "message": str(error) or "Please enter valid travel details."
        }), 400

    except Exception:
        app.logger.exception("Travel planning error.")
        return jsonify({
            "success": False,
            "message": "Unable to generate your travel plan."
        }), 500


@app.route("/api/test-orchestrate", methods=["GET"])
def test_orchestrate():
    """
    Health-check: makes a real request to the deployed Orchestrate agent.
    Returns success/failure and deployment metadata.
    Never exposes credentials.
    """
    result = test_orchestrate_connection()
    status_code = 200 if result.get("success") else 503
    return jsonify(result), status_code


@app.route("/api/test-granite", methods=["GET"])
def test_granite():
    """
    Legacy health-check for IBM Granite (watsonx.ai foundation model).
    Granite is NOT used for itinerary generation — this endpoint is
    retained as a diagnostic tool only.
    """
    from services.granite_service import test_granite_connection
    result = test_granite_connection()
    status_code = 200 if result.get("success") else 503
    return jsonify(result), status_code


if __name__ == "__main__":
    app.run(debug=True, port=5000)
