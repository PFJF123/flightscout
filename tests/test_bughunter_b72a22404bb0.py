"""Regression test for b72a22404bb0: search_flights(limit=N) must honor N.

The MCP wrapper previously passed `limit` only to SearchResult.to_dict(), while
flightscout.search() itself always truncated to its own default (20) before the
wrapper ever saw the result. A request for more than 20 flights could therefore
never be honored, even when the upstream response had enough flights to satisfy it.

`mcp.server.fastmcp` is an external dependency that may not be installed in every
test environment, so it is stubbed here with an identity `@tool()` decorator (the
same stubbing the original repair evidence used) purely so flightscout.mcp_server
can be imported; the real flightscout.search / flightscout.models code runs
unmocked.
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

if "mcp.server.fastmcp" not in sys.modules:
    class _FakeFastMCP:
        def __init__(self, *args, **kwargs):
            pass

        def tool(self, *args, **kwargs):
            def decorator(fn):
                return fn
            return decorator

        def run(self, *args, **kwargs):
            pass

    fake_mcp = types.ModuleType("mcp")
    fake_mcp_server = types.ModuleType("mcp.server")
    fake_fastmcp = types.ModuleType("mcp.server.fastmcp")
    fake_fastmcp.FastMCP = _FakeFastMCP
    fake_mcp.server = fake_mcp_server
    fake_mcp_server.fastmcp = fake_fastmcp

    sys.modules.setdefault("mcp", fake_mcp)
    sys.modules.setdefault("mcp.server", fake_mcp_server)
    sys.modules.setdefault("mcp.server.fastmcp", fake_fastmcp)

import flightscout.search  # noqa: F401  (ensure submodule is imported/patchable)
from flightscout import mcp_server

search_mod = sys.modules["flightscout.search"]


def test_regression(monkeypatch, fli_resp):
    # Case 1: upstream has exactly as many flights as a limit above the old
    # internal default (20) — all of them must come back, not just 20.
    monkeypatch.setattr(search_mod, "run_fli", lambda *a, **k: fli_resp(50, price=200.0))
    result = mcp_server.search_flights("BOS", "BCN", "2026-10-09", limit=50)
    assert result["count"] == 50
    assert len(result["flights"]) == 50
    assert result["best"]["price"] == 200.0
    assert result["route"] == "BOS->BCN"
    assert result["book_url"].startswith("https://www.google.com/travel/flights?q=")

    # Case 2: a smaller limit must still cap the returned list.
    monkeypatch.setattr(search_mod, "run_fli", lambda *a, **k: fli_resp(50, price=200.0))
    result = mcp_server.search_flights("BOS", "BCN", "2026-10-09", limit=5)
    assert result["count"] == 50
    assert len(result["flights"]) == 5

    # Case 3: upstream has fewer flights than the requested limit — no crash,
    # and no phantom flights get fabricated.
    monkeypatch.setattr(search_mod, "run_fli", lambda *a, **k: fli_resp(3, price=150.0))
    result = mcp_server.search_flights("BOS", "BCN", "2026-10-09", limit=50)
    assert result["count"] == 3
    assert len(result["flights"]) == 3

    # Case 4: empty upstream result — no flights, no best, but shape intact.
    monkeypatch.setattr(search_mod, "run_fli", lambda *a, **k: fli_resp(0))
    result = mcp_server.search_flights("BOS", "BCN", "2026-10-09", limit=50)
    assert result["count"] == 0
    assert result["flights"] == []
    assert result["best"] is None
