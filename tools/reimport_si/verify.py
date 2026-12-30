"""Exercise a disposable gateway in GitHub Actions without real upstream requests."""
import json
import os
import secrets
import tempfile
from pathlib import Path
from unittest.mock import patch

import requests

import reimport_si as imp


def verify_seed3d_upgrade():
    catalog = json.loads((imp.ROOT / "catalog.json").read_text(encoding="utf8"))
    target = next(row for row in catalog["data"] if row["model_name"] == "sd3d-3.0")
    old_keys = ["tripo-image", "tripo-query"]
    previous = dict(target, supported_endpoint_types=old_keys)
    assert imp.can_upgrade_seed3d(previous, target)
    assert not imp.can_upgrade_seed3d(dict(previous, description="custom"), target)
    assert not imp.can_upgrade_seed3d(dict(previous, icon="another"), target)
    assert not imp.can_upgrade_seed3d(dict(previous, supported_endpoint_types=["tripo-image"]), target)

    def endpoints(keys):
        return imp.encode({k: catalog["supported_endpoint"][k] for k in keys})

    metadata = {"model_name": target["model_name"], "description": target["description"],
                "endpoints": endpoints(target["supported_endpoint_types"])}
    assert imp.can_upgrade_seed3d(dict(metadata, endpoints=endpoints(old_keys)), metadata)
    assert not imp.can_upgrade_seed3d(dict(metadata, endpoints="{}"), metadata)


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


def verify_video_tasks(si):
    def run(hook, *args):
        return si.call("POST", "/api/plugin/task/si-video/dryrun", {"hook": hook, "args": args})

    for model, base, path, status in [
        ("sd-2-5", imp.LINGYA, "/api/videos", "succeeded"),
        ("sd-2-6-flash-480p", imp.LINGYA, "/api/videos", "succeeded"),
        ("sd-2-6-flash", imp.LINGYA, "/api/videos", "succeeded"),
        ("omni-flash-1.2", imp.FLOW, "/v1/videos", "completed"),
        ("kling-4.0", imp.LEO, "/v1/videos", "succeeded"),
    ]:
        request = {"seconds": "6", "watermark": False, "video_urls": ["https://example.org/input.mp4"],
                   "input_video_seconds": 1, "channel": "other"}
        ctx = {"model": model, "baseUrl": base, "apiKey": "fixture", "requestBody": request}
        submit = run("buildSubmitRequest", ctx)
        assert submit["url"] == base + path + ("/generate" if base == imp.LINGYA else "")
        assert submit["body"]["duration"] == 6 and submit["body"]["watermark"] is False
        assert "channel" not in submit["body"] and "input_video_seconds" not in submit["body"]
        assert run("extractUsage", ctx) == {"seconds": 6, "input_video_seconds": 0 if base == imp.FLOW else 30}
        ctx.update(run("parseSubmitResponse", ctx, {"body": {"id": "task-id"}}))
        assert run("buildQueryRequest", ctx)["url"] == base + path + "/task-id"
        body = {"id": "task-id", "status": status, "billing_usage": {
            "version": 1, "input_video_seconds": 3.5, "input_video_seconds_source": "verified"}}
        url = "https://example.org/video.mp4"
        body.update({"data": [{"url": url}]} if base == imp.LEO else {"video_url": url})
        result = run("parseTaskResult", ctx, body)
        assert result["status"] == "SUCCESS" and result["url"] == url
        assert run("extractUsageOnComplete", ctx, result, body) == {
            "seconds": 6, "input_video_seconds": 0 if base == imp.FLOW else 3.5}
        if base != imp.FLOW:
            body["billing_usage"]["input_video_seconds"] = -1
            assert run("parseTaskResult", ctx, body)["status"] == "FAILURE"
        for invalid in (0, 100, -1, 4.5, True, "6s"):
            request["seconds"] = invalid
            res = si.session.post(si.base + "/api/plugin/task/si-video/dryrun",
                                  json={"hook": "buildSubmitRequest", "args": [ctx]}, timeout=10)
            assert res.status_code == 200 and res.json()["success"] is False


def verify_consolidation(si, inventory, keys, plan):
    # Split the image channel back into two v3 rows, then migrate through the
    # real management API without reading or resubmitting the original key.
    original = next(c for c in si.all("/api/channel/") if c["name"] == "imgs")
    spec = {**plan["channels"]["imgs"], "remark": "", "tag": "reimport-si:v3"}
    left, right = spec["models"].split(",", 1)
    si.call("PUT", "/api/channel/", {**spec, "id": original["id"], "models": right,
            "name": "reimport-si:v3:imgs:default"})
    si.call("POST", "/api/channel/", {"mode": "single", "channel": {
        **spec, "models": left, "status": 1, "key": keys["imgs"], "group": "default,stable",
        "name": "reimport-si:v3:imgs:default,stable"}})
    migration = imp.prepare(si, inventory, keys, imp.PURCHASE_GROUPS, consolidate=True)
    assert migration["migration"]["updates"] == {"imgs": original["id"]}
    assert len(migration["migration"]["retire"]) == 1
    imp.consolidate_channels(si, migration)
    current = si.all("/api/channel/")
    assert {r["tag"] for r in current} == {"zc", "imgs", "leo", "lingya", "flow"}
    assert len(current) == 7 and all(r["group"] == "default" for r in current)
    assert next(r for r in current if r["name"] == "imgs")["models"] == spec["models"]

    # The gateway can retain plugin-specific entries after metadata deletion.
    # Never clear an active target or a price edited after the snapshot.
    orphan = {"model_name": "wan-3.0-dmj", "version": "old-version",
              "configured": {"billing_setting.plugin_billing_expr": {"media-task": "old"}}}
    active = {**orphan, "model_name": "wan-3.0-jkn"}
    music = {"model_name": "suno-v6-gc", "version": "music-version",
             "configured": {"billing_setting.plugin_billing_expr": {"sunoapi": "old"}}}
    with patch.object(si, "call", side_effect=[{"entries": [active, orphan, music]}, None,
                                               {"entries": [active]}]) as calls:
        imp.clear_legacy_overrides(si, {orphan["model_name"], music["model_name"]})
        assert calls.call_args_list[1].args == ("PATCH", "/api/option/model_pricing", {"changes": [
            {"model_name": "wan-3.0-dmj", "expected_version": "old-version", "pricing": {}},
            {"model_name": "suno-v6-gc", "expected_version": "music-version", "pricing": {}}]})


def verify():
    verify_seed3d_upgrade()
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
        assert len(plan["routes"]) == 4 + 12 + len(presets)
        # All six aliases must survive deletion of every legacy channel.
        products = [{"family": name, "model": target, "version": version, "enabled": True,
                     "kind": "video", "resolutions": {"720p": {"mode": "per_second", "reference_mode": "off"}}}
                    for name, (target, version) in imp.LEO_CONTRACTS.items()]
        source = {**inventory, "leo": products, "leo_models": [p["model"] for p in products]}
        routes = imp.plan_routes(plan["catalog"], source, models)
        specs = imp.channel_specs(plan["catalog"], routes)
        assert len(specs) == 7 and len(routes) == len(plan["routes"]) + 6
        assert all(routes[p["family"]][3] == p["model"] for p in products)
        products[0]["version"] = "unexpected"
        assert products[0]["family"] not in imp.plan_routes(plan["catalog"], source, models)
        for name in presets:
            expected = "lingya" if name.startswith("sd-") else "flow" if name == "omni-flash-1.2" else "leo"
            assert plan["routes"][name][0] == expected
        assert all(plan["routes"][name][0] == "imgs" for name in inventory["image_routes"])
        inventory["leo_models"] = sorted(imp.TRIPO_MODELS)
        plan = imp.prepare(si, inventory, keys, imp.PURCHASE_GROUPS)
        assert set(plan["channels"]["leo / tripo"]["models"].split(",")) == imp.TRIPO_MODELS
        community = (imp.ROOT / "tripo.community.js").read_text(encoding="utf8")
        si.call("POST", "/api/plugin/task", {"source": community, "enabled": True})
        from tripo_scope import scoped_plan
        class ExistingV5:
            def call(self, *args):
                return si.call(*args)
            def all(self, path):
                return [{"name": "leo / si-video", "remark": "reimport-si:v5", "base_url": imp.LEO,
                         "status": 1, "models": "muse-video-2"}]
            def options(self):
                opts = {**si.options(), **plan["options"]}
                catalog = json.loads(opts[imp.CATALOG])
                catalog["data"] = [row for row in catalog["data"] if row["tags"] != "3D"]
                catalog["vendors"] = [v for v in catalog["vendors"] if v["name"] not in ("Tripo","Hyper3D")]
                catalog["vendors"].extend([{"id":20, "name":"PixVerse"}, {"id":21, "name":"Midjourney"}])
                opts[imp.CATALOG] = imp.encode(catalog)
                return opts
        scoped = scoped_plan(ExistingV5())
        assert {p["model_name"] for p in scoped["prices"]} == imp.TRIPO_MODELS
        assert set(scoped["channels"]) == {"leo / tripo"}
        assert all(r["vendor_id"] not in (20,21) for r in scoped["catalog"]["data"])
        imp.apply(si, plan, keys, journal, imp.VIDEO_PLUGIN, imp.ROOT / "tripo.js")
        verify_video_tasks(si)
        assert all(key not in journal.read_text() for key in keys.values())
        videos = {r["model_name"] for r in plan["catalog"]["data"] if r["tags"] == "Video"}
        assert videos & plan["routes"].keys() and videos - plan["routes"].keys()
        def prices(lang):
            response = requests.get(base + "/api/pricing", params={"lang": lang}, timeout=10)
            result = response.json()
            assert result["success"] and len(result["data"]) == 92
            assert result["auto_groups"] == ["default"] and result["group_ratio"] == {"default": 1}
            assert set(result["usable_group"]) == {"default"}
            assert all(m["enable_groups"] == ["default"] for m in result["data"])
            endpoints = result["supported_endpoint"]
            assert endpoints["openai-video"] == {"method": "POST", "path": "/v1/videos"}
            assert not any(k.startswith(("seedance-", "vidu-", "kling-", "happyhorse-")) for k in endpoints)
            for m in result["data"]:
                if m["model_name"] in videos:
                    expected = ["openai-video"] if m["model_name"] in plan["routes"] else []
                    assert m["supported_endpoint_types"] == m["available_endpoint_types"] == expected
                    assert "Ark" not in m["description"] and "DashScope" not in m["description"]
            return {m["model_name"]: m for m in result["data"]}
        rows = prices("en")
        for name in imp.TRIPO_MODELS:
            assert rows[name]["available"] and "tripo-image" in rows[name]["supported_endpoint_types"]
            assert ("tripo-text" in rows[name]["supported_endpoint_types"]) == (name != "sd3d-3.0")
            assert ("tripo-multiview" in rows[name]["supported_endpoint_types"]) == (name == "sd3d-3.0")
        assert len(rows) == 92 and "gpt-image-2.6" not in rows
        assert {k for k, m in rows.items() if m["available"]} == set(plan["routes"])
        assert rows["gpt-image-2"]["model_price"] == 0.011
        assert rows["kling-4.0"]["group_model_price"]["default"] == 0.071
        assert rows["kling-4.0-1080p"]["group_model_price"]["default"] == 0.115
        assert rows["minimax-h3"]["group_model_price"]["default"] == 0.045
        assert rows["happyhorse-1.0"]["group_model_price"] == {"default": 0.053}
        assert set(rows["happyhorse-1.0"]["group_pricing_rule"]) == {"default"}
        assert rows["sd-2-6-flash-480p"]["model_price"] == 0.018
        assert rows["sd-2-6-flash"]["model_price"] == 0.027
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
        verify_consolidation(si, inventory, keys, plan)
        again = imp.prepare(si, inventory, keys, imp.PURCHASE_GROUPS)
        assert not again["options"] and not again["prices"]
        assert again["existing"].keys() == plan["channels"].keys()
        imp.rollback(si, journal)
        assert si.call("GET", "/api/plugin/task/" + imp.TRIPO_KEY)["source"] == community
        assert not si.options().get(imp.CATALOG)
        assert not any(c["status"] == 1 for c in si.all("/api/channel/"))
        print("Catalog, pricing, languages, idempotency and rollback verified")


if __name__ == "__main__":
    verify()
