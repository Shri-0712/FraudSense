"""The decision-flow trace must reproduce the stored score from its components and follow the router's branch."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if not (ROOT / "data" / "processed" / "fraudsense.db").exists():
    pytest.skip("database not built", allow_module_level=True)
sys.path.insert(0, str(ROOT))
from fastapi.testclient import TestClient  # noqa: E402
from app.api_server import app  # noqa: E402

TAIL = {"ALLOW": "settle", "CHALLENGE": "challenge", "HOLD_FOR_REVIEW": "case"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("action", ["HOLD_FOR_REVIEW", "CHALLENGE", "ALLOW"])
def test_trace_reconstructs_score_and_branch(client, action):
    tx = client.get("/api/transactions", params={"action": action, "limit": 3}).json()["transactions"]
    assert tx
    for t in tx:
        tr = client.get(f"/api/transactions/{t['event_id']}/trace").json()
        assert tr["scored"] and tr["action"] == action
        assert tr["reconstruction_error"] < 1e-6
        assert abs(tr["p_fraud"] - t["p_fraud"]) < 1e-6
        for stage in ["payment", "features", "graph", "gbdt", "ensemble", "calibration", "conformal", "router", "policy", TAIL[action]]:
            assert stage in tr["stages"], stage
        others = set(TAIL.values()) - {TAIL[action]}
        assert not others & set(tr["stages"])


def test_flow_summary_counts_add_up(client):
    s = client.get("/api/flow/summary").json()
    assert set(s["by_action_in_db"]) == {"ALLOW", "CHALLENGE", "HOLD_FOR_REVIEW"}
    assert abs(sum(s["test_rates"].values()) - 1) < 1e-3
