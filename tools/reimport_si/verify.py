"""Exercise a disposable gateway in GitHub Actions without real upstream requests."""
import os
import secrets
import tempfile
from pathlib import Path
from unittest.mock import patch

import requests

import reimport_si as imp


def verify_alias_pricing():
    alias, target = "wan-3.0", "wan-3.0-jkn"
    schema = {"seconds": {"type": "number"}}
    old = {imp.MODE: "tiered_expr", imp.EXPR: 'tier("video", u("seconds") * 0.074118)'}
    new = {**old, imp.EXPR: 'tier("video", u("seconds") * 0.075)'}
    routes = {alias: ("leo", imp.LEO, 61, target)}
    entry = {"model_name": alias, "usage_schema": schema, "version": "v1", "configured": {}}
    snapshot = {"entries": [entry, {"model_name": target, "usage_schema": schema, "configured": old}]}
    with patch.object(imp.Gateway, "call", return_value=snapshot):
        si = imp.Gateway("http://127.0.0.1:3010", 1, "unused")
        assert imp.alias_price_updates(si, routes)[0]["pricing"] == old
        entry["configured"] = old
        assert not imp.alias_price_updates(si, routes)
        pending = [{"model_name": target, "pricing": new}]
        assert imp.alias_price_updates(si, routes, pending)[0]["pricing"] == new
        entry["usage_schema"] = {}
        try:
            imp.alias_price_updates(si, routes, pending)
        except ValueError as error:
            assert "Unverified usage" in str(error)
        else:
            raise AssertionError("Missing alias usage schema accepted")


def verify():
    assert os.environ["GITHUB_ACTIONS"] == "true"
    base = "http://127.0.0.1:3010"
    user = {"username": "ciadmin", "password": "CI1!" + secrets.token_hex(10)}
    assert requests.post(base + "/api/setup", json={**user, "confirmPassword": user["password"]},
                         timeout=10).json()["success"]
    identity = requests.post(base + "/api/user/login", json=user, timeout=10).json()["data"]
    si = imp.Gateway(base, identity["user"]["id"], identity["access_token"])
    si.call("PUT", "/api/option/", {"key": "USDExchangeRate", "value": "6.8"})
    inventory = {"image_routes": ["gpt-image-2"], "leo": [], "leo_models": [],
                 "lingya": [], "flow": ["nano-banana-3"]}
    models = {"gpt": {"gpt-6-sol", "gpt-6.2-astra", "gpt-image-2.6", "unknown"},
              "claude": {"claude-haiku-5-5", "claude-opus-4-6"}}
    keys = {k: secrets.token_hex(16) for k in ("gpt", "claude", "imgs", "lingya", "leo", "flow")}
    with tempfile.TemporaryDirectory() as temp, patch.object(imp, "discover_zcapi", return_value=models):
        journal = Path(temp) / "snapshot.json"
        plan = imp.prepare(si, inventory, keys, imp.PURCHASE_GROUPS)
        assert len(plan["routes"]) == 5
        assert plan["sources"]["flow"]["pending"] == ["nano-banana-3"]
        assert plan["routes"]["gpt-image-2"][0] == "imgs"
        assert imp.usd("0.85", imp.MARKUP, "6.8") == 0.15
        assert imp.usd("0.00001", imp.MARKUP, "6.8") == 0.001
        assert imp.usd("0.36", imp.MARKUP, "6.8") == 0.064
        verify_alias_pricing()
        separate = {"wan-3.0", "wan-3.0-prime", "happyhorse-1.1", "hailuo-2.3", "muse-video",
                    "vidu-q4", "grok-imagine-video-1.5-preview"}
        presets = [r["model_name"] for r in plan["catalog"]["data"]
                   if r["tags"] == "Video" and r["model_name"] not in separate]
        inventory["image_routes"] = [r["model_name"] for r in plan["catalog"]["data"] if r["tags"] == "Image"]
        for source in ("flow", "leo_routes", "lingya_routes"):
            inventory[source] = presets
        plan = imp.prepare(si, inventory, keys, imp.PURCHASE_GROUPS)
        assert len(plan["routes"]) == 4 + 12 + 29
        for name in presets:
            expected = "lingya" if name.startswith("sd-") else "flow" if name == "omni-flash-1.2" else "leo"
            assert plan["routes"][name][0] == expected
        assert all(plan["routes"][name][0] == "imgs" for name in inventory["image_routes"])
        imp.apply(si, plan, keys, journal, imp.VIDEO_PLUGIN)
        assert all(key not in journal.read_text() for key in keys.values())
        def prices(lang):
            response = requests.get(base + "/api/pricing", params={"lang": lang}, timeout=10)
            result = response.json()
            assert result["success"] and len(result["data"]) == 81
            return {m["model_name"]: m for m in result["data"]}
        rows = prices("en")
        assert len(rows) == 81 and "gpt-image-2.6" not in rows
        assert {k for k, m in rows.items() if m["available"]} == set(plan["routes"])
        assert rows["gpt-image-2"]["model_price"] == 0.011
        assert rows["minimax-h3"]["group_model_price"]["default"] == 0.045
        assert rows["happyhorse-1.0"]["group_pricing_rule"]["official"]["dimensions"]["resolution_prices"]["1080p"] == 0.053
        assert rows["sd-2-5"]["group_pricing_rule"]["default"]["reference_video"]["max_seconds"] == 30
        assert 'len < 272000' in rows["gpt-6-sol"]["billing_expr"]
        assert 'p * 0.36 + c * 1.8' in rows["gpt-6-sol"]["billing_expr"]
        assert 'len < 100001' in rows["claude-haiku-5-5"]["billing_expr"]
        assert 'cr * 0.001 + cc * 0.008' in rows["claude-haiku-5-5"]["billing_expr"]
        assert rows["nano-banana-2-lite"]["group_pricing_rule"]["default"]["dimensions"]["resolution_prices"] == {"1k": 0.009, "2k": 0.009}
        assert 'cc1h * 0.6' in rows["claude-opus-4-6"]["billing_expr"]
        for language in ("zhCN", "zhTW", "ja", "fr", "vi", "ru"):
            localized = prices(language)
            assert localized["sd-2-5"]["description"] != rows["sd-2-5"]["description"]
            assert all(m["description"] for m in localized.values())
        again = imp.prepare(si, inventory, keys, imp.PURCHASE_GROUPS)
        assert not again["options"] and not again["prices"]
        assert again["existing"].keys() == plan["channels"].keys()
        imp.rollback(si, journal)
        assert not si.options().get(imp.CATALOG)
        assert not any(c["status"] == 1 for c in si.all("/api/channel/"))
        print("Catalog, pricing, languages, idempotency and rollback verified")


if __name__ == "__main__":
    verify()
