import pytest

from tests import query_contract
from tests.mock_server_fixtures import MOCK_SERVER_ROOT
from tests.query_cases import ALL_REQUEST_CASES


pytestmark = pytest.mark.integration

MOCK_REQUESTS = MOCK_SERVER_ROOT / "requests"


def test_request_cases_match_mock_server_request_fixtures():
    query_contract.assert_fixture_parity(
        ALL_REQUEST_CASES,
        MOCK_REQUESTS,
        expected_case_count=93,
        expected_endpoint_count=82,
    )
