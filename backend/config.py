
import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from backend/.env
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# ------------------------------------------------------------------
# IBM watsonx Orchestrate / deployed-agent credentials
# ------------------------------------------------------------------
# ORCHESTRATE_URL    : watsonx.ai regional base URL
#                      e.g. https://eu-de.ml.cloud.ibm.com
# ORCHESTRATE_API_KEY: IBM Cloud IAM API key used to obtain a bearer
#                      token for the watsonx.ai REST API.
# ORCHESTRATE_AGENT_ID: watsonx.ai deployment ID of the
#                       "TripWise Travel Coordinator" agent
#                       (visible in the deployment details page).

ORCHESTRATE_API_KEY  = os.getenv("ORCHESTRATE_API_KEY")
ORCHESTRATE_URL      = os.getenv("ORCHESTRATE_URL")
ORCHESTRATE_AGENT_ID = os.getenv("ORCHESTRATE_AGENT_ID")

# Request timeout for a single Orchestrate API call (seconds).
ORCHESTRATE_TIMEOUT = int(os.getenv("ORCHESTRATE_TIMEOUT", "90"))

# ------------------------------------------------------------------
# IBM watsonx.ai credentials (kept for the /api/test-granite
# health-check endpoint only — not used in itinerary generation)
# ------------------------------------------------------------------
IBM_API_KEY    = os.getenv("IBM_API_KEY")
IBM_PROJECT_ID = os.getenv("IBM_PROJECT_ID")
IBM_URL        = os.getenv("IBM_URL", "https://eu-de.ml.cloud.ibm.com")

GRANITE_MODEL_ID = os.getenv("GRANITE_MODEL_ID", "ibm/granite-4-h-small")
GRANITE_REQUEST_TIMEOUT = int(os.getenv("GRANITE_REQUEST_TIMEOUT", "60"))


def validate_orchestrate_config():
    """
    Raise ValueError listing every missing Orchestrate credential.
    Never prints or returns credential values.
    """
    missing = []
    if not ORCHESTRATE_API_KEY:
        missing.append("ORCHESTRATE_API_KEY")
    if not ORCHESTRATE_URL:
        missing.append("ORCHESTRATE_URL")
    if not ORCHESTRATE_AGENT_ID:
        missing.append("ORCHESTRATE_AGENT_ID")
    if missing:
        raise ValueError(
            "Missing IBM watsonx Orchestrate configuration: "
            + ", ".join(missing)
            + ". Add these to your .env file."
        )
    return True


def validate_ibm_config():
    """Legacy validator kept for the /api/test-granite endpoint."""
    missing = []
    if not IBM_API_KEY:
        missing.append("IBM_API_KEY")
    if not IBM_PROJECT_ID:
        missing.append("IBM_PROJECT_ID")
    if not IBM_URL:
        missing.append("IBM_URL")
    if missing:
        raise ValueError(
            "Missing IBM configuration: " + ", ".join(missing)
        )
    return True
