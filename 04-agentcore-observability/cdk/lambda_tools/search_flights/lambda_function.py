"""search_flights Lambda tool — queries the Duffel sandbox API for one-way flight offers.

Reads the Duffel API key from the Secrets Manager secret named in DUFFEL_SECRET_NAME
(set by CDK). Returns up to 5 offers sorted by price.

Event shape (AgentCore Gateway → Lambda):
    {"origin": "JFK", "destination": "MIA", "departure_date": "2026-08-01"}
"""

import functools
import json
import os
import urllib.error
import urllib.parse
import urllib.request

import boto3
from botocore.exceptions import ClientError

DUFFEL_API_BASE_URL = "https://api.duffel.com"
DUFFEL_API_VERSION = "v2"


@functools.lru_cache(maxsize=1)
def _duffel_api_key() -> str:
    secret_name = os.environ["DUFFEL_SECRET_NAME"]
    try:
        return boto3.client("secretsmanager").get_secret_value(SecretId=secret_name)["SecretString"]
    except ClientError as e:
        raise RuntimeError(
            f"Could not read secret {secret_name}: create it as in cdk/README.md, Deploy step 3"
        ) from e


def _duffel_headers() -> dict:
    return {
        "Authorization": f"Bearer {_duffel_api_key()}",
        "Duffel-Version": DUFFEL_API_VERSION,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def _search_offers(origin: str, destination: str, departure_date: str) -> dict:
    payload = {
        "data": {
            "slices": [{"origin": origin.upper(), "destination": destination.upper(),
                        "departure_date": departure_date}],
            "passengers": [{"type": "adult"}],
            "cabin_class": "economy",
        }
    }
    url = f"{DUFFEL_API_BASE_URL}/air/offer_requests?return_offers=true"
    if urllib.parse.urlparse(url).scheme not in ("https", "http"):
        raise ValueError(f"Unexpected URL scheme in Duffel API URL: {url!r}")
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=_duffel_headers(),
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"error": "search_failed", "status_code": e.code}

    data = body.get("data", {})
    offers = sorted(data.get("offers", []),
                    key=lambda o: float(o.get("total_amount", 1e9)))[:5]
    results = []
    for o in offers:
        seg = o.get("slices", [{}])[0].get("segments", [{}])[0]
        results.append({
            "offer_id": o.get("id"),
            "airline": o.get("owner", {}).get("name"),
            "total_amount": o.get("total_amount"),
            "currency": o.get("total_currency"),
            "departing_at": seg.get("departing_at"),
            "arriving_at": seg.get("arriving_at"),
        })
    return {"origin": origin.upper(), "destination": destination.upper(), "offers": results}


def handler(event, context):
    origin = event.get("origin")
    destination = event.get("destination")
    departure_date = event.get("departure_date")
    if not (origin and destination and departure_date):
        return {"statusCode": 400,
                "body": json.dumps({"error": "missing required fields",
                                    "required": ["origin", "destination", "departure_date"]})}

    result = _search_offers(origin, destination, departure_date)
    return {"statusCode": 200, "body": json.dumps(result)}
