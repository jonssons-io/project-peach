"""Integration tests call the API of the running local compose stack. They are skipped unless asked for."""

import os

import pytest


def pytest_collection_modifyitems(config, items):
    if os.environ.get("RUN_LIVE_API_TESTS"):
        return
    skip = pytest.mark.skip(reason="Set RUN_LIVE_API_TESTS=1 (scripts/run_integration_tests.sh does) to run them")
    for item in items:
        if "tests/integration/" in item.nodeid:
            item.add_marker(skip)
