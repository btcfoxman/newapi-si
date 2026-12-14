"""Exercise a disposable gateway in GitHub Actions without real upstream requests."""
import os
import secrets
import tempfile
from pathlib import Path
from unittest.mock import patch

import requests

import reimport_si as imp


def verify():
    assert os.environ["GITHUB_ACTIONS"] == "true"
    base = "http://127.0.0.1:3010"
    user = {"username": "ciadmin", "password": "CI1!" + secrets.token_hex(10)}
    assert requests.post(base + "/api/setup", json={**user, "confirmPassword": user["password"]},
                         timeout=10).json()["success"]
    identity = requests.post(base + "/api/user/login", json=user, timeout=10).json()["data"]
    si = imp.Gateway(base, identity["user"]["id"], identity["access_token"])
    si.call("PUT", "/api/option/", {"key": "USDExchangeRate", "value": "6.8"})
    inventory = {"image_routes": ["gpt-image-2"], "leo": [], "lingya": [], "flow": []}
    models = {"gpt": {"gpt-6-sol", "gpt-6.2-astra", "gpt-image-2.6", "unknown"},
              "claude": {"claude-haiku-5-5", "claude-opus-4-6"}}
    keys = {k: secrets.token_hex(16) for k in ("gpt", "claude", "imgs")}
    with tempfile.TemporaryDirectory() as temp, patch.object(imp, "discover_zcapi", return_value=models):
        journal = Path(temp) / "snapshot.json"
        plan = imp.prepare(si, inventory, keys, imp.PURCHASE_GROUPS)
        assert len(plan["routes"]) == 5
        imp.apply(si, plan, keys, journal)
        assert all(key not in journal.read_text() for key in keys.values())
        def prices(lang):
            response = requests.get(base + "/api/pricing", params={"lang": lang}, timeout=10)
            result = response.json()
            assert result["success"] and len(result["data"]) == 81
            return {m["model_name"]: m for m in result["data"]}
        rows = prices("en")
        assert len(rows) == 81 and "gpt-image-2.6" not in rows
        assert {k for k, m in rows.items() if m["available"]} == set(plan["routes"])
        assert rows["gpt-image-2"]["model_price"] == 0.010588
        assert rows["minimax-h3"]["group_model_price"]["default"] == 0.044118
        assert rows["happyhorse-1.0"]["group_pricing_rule"]["official"]["dimensions"]["resolution_prices"]["1080p"] == 0.052941
        assert rows["sd-2-5"]["group_pricing_rule"]["default"]["reference_video"]["max_seconds"] == 30
        assert 'len < 272000' in rows["gpt-6-sol"]["billing_expr"]
        assert 'p * 0.36 + c * 1.8' in rows["gpt-6-sol"]["billing_expr"]
        assert 'len < 100001' in rows["claude-haiku-5-5"]["billing_expr"]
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
