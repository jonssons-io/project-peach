"""The ready-made meal stubs: the contract has the operations before their implementation lands.

TODO(#56): the implementation PR replaces these tests with the real ones.
"""

import pytest

MEAL_ID = "7b2e4c1a-9d3f-4e8b-a6c5-2f1d0e9b8a73"
BODY = {"recipeId": "5d8a1f3e-2c4b-4e6a-9f7d-1b3c5e7a9d2f", "servings": 4}

OPERATIONS = [
    ("GET", "/api/v1/freezer-meals", None),
    ("POST", "/api/v1/freezer-meals", BODY),
    ("PUT", f"/api/v1/freezer-meals/{MEAL_ID}", BODY),
    ("DELETE", f"/api/v1/freezer-meals/{MEAL_ID}", None),
]


@pytest.mark.parametrize(("method", "path", "body"), OPERATIONS)
def test_each_freezer_meal_operation_is_501_problem_json_until_it_is_built(
    client, local_auth_header, method, path, body
):
    resp = client.request(method, path, json=body, headers=local_auth_header)

    assert resp.status_code == 501
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {"status": 501, "title": "Not Implemented", "detail": "Not implemented yet."}


@pytest.mark.parametrize(("method", "path", "body"), OPERATIONS)
def test_each_freezer_meal_operation_still_needs_a_token(client, method, path, body):
    # scripts/check_release.sh checks every contract operation answers 401 without a token, so the route exists.
    resp = client.request(method, path, json=body)

    assert resp.status_code == 401
