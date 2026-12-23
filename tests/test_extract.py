import pytest
import requests

from extract import ExtractionError, extract_api_response


def eia_payload(total, records):
    return {"response": {"total": total, "data": records}}


class FakeResponse:
    def __init__(self, payload=None, status_error=None, json_error=None):
        self.payload = payload
        self.status_error = status_error
        self.json_error = json_error
        self.raise_for_status_called = False

    def raise_for_status(self):
        self.raise_for_status_called = True
        if self.status_error:
            raise self.status_error

    def json(self):
        if self.json_error:
            raise self.json_error
        return self.payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        return self.responses.pop(0)


def test_extract_fetches_pages_with_explicit_length_and_timeout():
    records = [
        {"period": "2024-01-01", "respondent": "ERCO", "fueltype": "NG", "value": 1},
        {"period": "2024-01-01", "respondent": "ERCO", "fueltype": "WND", "value": 2},
    ]
    first_page = FakeResponse(eia_payload(2, records[:1]))
    second_page = FakeResponse(eia_payload(2, records[1:]))
    session = FakeSession([first_page, second_page])

    total, extracted_records = extract_api_response(
        "test-key", page_size=1, timeout=12, session=session
    )

    assert total == 2
    assert extracted_records == records
    assert [call["params"]["offset"] for call in session.calls] == [0, 1]
    assert all(call["params"]["length"] == 1 for call in session.calls)
    assert all(call["timeout"] == 12 for call in session.calls)
    assert first_page.raise_for_status_called
    assert second_page.raise_for_status_called


def test_extract_fails_when_api_key_is_missing():
    with pytest.raises(ExtractionError, match="EIA_API_KEY"):
        extract_api_response("")


def test_extract_fails_for_missing_response_payload():
    session = FakeSession([FakeResponse({"not_response": {}})])

    with pytest.raises(ExtractionError, match="response"):
        extract_api_response("test-key", session=session)


def test_extract_fails_for_non_list_data():
    session = FakeSession([FakeResponse({"response": {"total": 1, "data": {}}})])

    with pytest.raises(ExtractionError, match="response.data"):
        extract_api_response("test-key", session=session)


def test_extract_fails_when_page_is_incomplete():
    session = FakeSession(
        [
            FakeResponse(
                eia_payload(
                    2,
                    [
                        {
                            "period": "2024-01-01",
                            "respondent": "ERCO",
                            "fueltype": "NG",
                            "value": 1,
                        }
                    ],
                )
            ),
        ]
    )

    with pytest.raises(ExtractionError, match="incomplete data"):
        extract_api_response("test-key", session=session)


def test_extract_fails_on_page_http_error():
    session = FakeSession(
        [
            FakeResponse(
                eia_payload(1, []),
                status_error=requests.HTTPError("server error"),
            ),
        ]
    )

    with pytest.raises(ExtractionError, match="request failed"):
        extract_api_response("test-key", session=session)
