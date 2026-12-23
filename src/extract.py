from contextlib import nullcontext

import requests


EIA_DAILY_FUEL_TYPE_URL = (
    "https://api.eia.gov/v2/electricity/rto/daily-fuel-type-data/data/"
)

EIA_DAILY_FUEL_TYPE_PARAMS = {
    "frequency": "daily",
    "data[0]": "value",
    "facets[respondent][]": "ERCO",
    "facets[timezone][]": "Central",
    "sort[0][column]": "period",
    "sort[0][direction]": "desc",
    # Rows on a given day need a stable order across page boundaries.
    "sort[1][column]": "fueltype",
    "sort[1][direction]": "asc",
}


class ExtractionError(Exception):
    """Raised when the EIA API response cannot be safely extracted."""


def _build_params(api_key, page_size, offset):
    return {
        **EIA_DAILY_FUEL_TYPE_PARAMS,
        "api_key": api_key,
        "length": page_size,
        "offset": offset,
    }


def _request_json(session, params, timeout):
    offset = params.get("offset")
    try:
        response = session.get(
            EIA_DAILY_FUEL_TYPE_URL,
            params=params,
            timeout=timeout,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        # Requests errors can include the full URL and its api_key query parameter.
        detail = type(exc).__name__
        if exc.response is not None:
            detail += f", HTTP {exc.response.status_code}"
        raise ExtractionError(
            f"EIA API request failed at offset {offset} ({detail})"
        ) from None

    try:
        return response.json()
    except ValueError:
        raise ExtractionError(
            f"EIA API returned invalid JSON at offset {offset}"
        ) from None


def _parse_total(total):
    try:
        parsed_total = int(total)
    except (TypeError, ValueError) as exc:
        raise ExtractionError(
            f"EIA response field response.total must be an integer; received {total!r}"
        ) from exc

    if parsed_total < 0:
        raise ExtractionError(
            f"EIA response field response.total cannot be negative; received {parsed_total}"
        )

    return parsed_total


def _parse_response_payload(response_json):
    if not isinstance(response_json, dict):
        raise ExtractionError(
            f"EIA response must be a JSON object; received {type(response_json).__name__}"
        )

    response_payload = response_json.get("response")
    if not isinstance(response_payload, dict):
        raise ExtractionError("EIA response is missing object field: response")

    if "total" not in response_payload:
        raise ExtractionError("EIA response is missing field: response.total")

    if "data" not in response_payload:
        raise ExtractionError("EIA response is missing field: response.data")

    records = response_payload["data"]
    if not isinstance(records, list):
        raise ExtractionError(
            "EIA response field response.data must be a list; "
            f"received {type(records).__name__}"
        )

    return _parse_total(response_payload["total"]), records


def extract_api_response(api_key, page_size=5000, timeout=30, session=None):
    if api_key is None or str(api_key).strip() == "":
        raise ExtractionError("Missing required EIA_API_KEY")

    if page_size <= 0:
        raise ExtractionError(f"Page size must be greater than zero; received {page_size}")

    if timeout <= 0:
        raise ExtractionError(f"Request timeout must be greater than zero; received {timeout}")

    # Caller-provided sessions belong to the caller.
    with (requests.Session() if session is None else nullcontext(session)) as client:
        records = []
        total = None
        while total is None or len(records) < total:
            offset = len(records)
            params = _build_params(api_key, page_size, offset)
            payload = _request_json(client, params, timeout)
            page_total, page = _parse_response_payload(payload)

            if total is None:
                total = page_total
            elif page_total != total:
                raise ExtractionError(
                    "EIA metadata total changed during pagination: "
                    f"initial={total}, offset={offset}, page_total={page_total}"
                )

            expected = min(page_size, total - offset)
            if len(page) != expected:
                issue = "incomplete data" if len(page) < expected else "an oversized page"
                raise ExtractionError(
                    f"EIA API returned {issue} at offset {offset}: "
                    f"expected={expected}, received={len(page)}"
                )
            records.extend(page)

    return total, records
