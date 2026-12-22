"""Keep local infrastructure checks opt-in without changing frozen study modules."""

import os
from pathlib import Path

import pytest


def pytest_collection_modifyitems(items):
    pilot = Path(__file__).parent / "study4_v41" / "test_pilot.py"
    snapshot = Path(__file__).parent / "three_way" / "test_study.py"
    for item in items:
        if (
            item.path == pilot
            and item.originalname in {"test_state", "test_tools"}
            and os.getenv("ESI_TEST_STUDY41") != "1"
        ):
            item.add_marker(
                pytest.mark.skip(
                    reason="set ESI_TEST_STUDY41=1 for the five-source pilot"
                )
            )
        if (
            item.path == snapshot
            and "data" in item.fixturenames
            and os.getenv("ESI_TEST_ENTERPRISE") != "1"
            and not Path("output/enterprise/bank").exists()
        ):
            item.add_marker(
                pytest.mark.skip(reason="requires the local enterprise bank snapshot")
            )
