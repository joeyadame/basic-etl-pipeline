import math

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

    session = session or requests.Session()
    metadata_params = _build_params(api_key, page_size, 0)
    metadata_response = _request_json(session, metadata_params, timeout)
    metadata_total_records, _ = _parse_response_payload(metadata_response)
    print(f"[EXTRACT] Metadata reports {metadata_total_records} total records.")

    paginated_response = []
    total_pages = math.ceil(metadata_total_records / page_size)

    for page_number in range(total_pages):
        offset = page_number * page_size
        page_params = _build_params(api_key, page_size, offset)
        print(f"[EXTRACT] Fetching page starting at offset {offset}.")
        page_response = _request_json(session, page_params, timeout)
        page_total_records, page_records = _parse_response_payload(page_response)

        if page_total_records != metadata_total_records:
            raise ExtractionError(
                "EIA metadata total changed during pagination: "
                f"initial={metadata_total_records}, offset={offset}, "
                f"page_total={page_total_records}"
            )

        if not page_records and len(paginated_response) < metadata_total_records:
            raise ExtractionError(
                f"EIA API returned an empty page at offset {offset} before all records "
                "were fetched"
            )

        paginated_response.extend(page_records)

    if len(paginated_response) != metadata_total_records:
        raise ExtractionError(
            "EIA API returned incomplete data: "
            f"metadata_total={metadata_total_records}, fetched={len(paginated_response)}"
        )

    return metadata_total_records, paginated_response
