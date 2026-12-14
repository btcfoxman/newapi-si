"""Import the IAPI model square. Run without --apply for a read-only plan."""
import argparse
import hashlib
import json
import os
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
from urllib.parse import urlencode

import requests


ROOT = Path(__file__).resolve().parent
MARKUP = Decimal("1.2")
PURCHASE_GROUPS = {"gpt": "plus", "claude": "cc-kiro"}
MODE = "billing_setting.billing_mode"
EXPR = "billing_setting.billing_expr"
CATALOG = "IAPIPublicCatalog"


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def amount(value):
    price = Decimal(str(value))
    if not price.is_finite() or price <= 0:
        raise ValueError("Expected a finite positive price or rate")
    return price


def usd(base, factor, exchange=1):
    price = (amount(base) * factor / amount(exchange)).quantize(Decimal("0.001"), rounding=ROUND_CEILING)
    return float(amount(price))


def number(value):
    return format(Decimal(str(value)).normalize(), "f")


def token_expression(tiers, fields, threshold=None):
    def leaf(name, coefficients):
        terms = [f"{key} * {number(value)}" for key, value in zip(fields, coefficients, strict=True)]
        return f'tier("{name}", {" + ".join(terms)})'

    if len(tiers) == 1:
        return leaf("base", tiers[0])
    return f'len < {threshold} ? {leaf("standard", tiers[0])} : {leaf("long context", tiers[1])}'


def convert_primary(row, exchange):
    if row["quota_type"] == 0:
        # Legacy input ratios price 500k tokens. Expressions use USD per million.
        price = amount(row["model_ratio"]) * 2
        fields = ["p", "c"]
        rates = [price, price * amount(row["completion_ratio"])]
        for key, field in [("cache_ratio", "cr"), ("create_cache_ratio", "cc")]:
            if key in row:
                fields.append(field)
                rates.append(price * amount(row[key]))
        converted = [usd(rate, MARKUP, exchange) for rate in rates]
        row["model_ratio"] = converted[0] / 2
        for key, rate in zip(("completion_ratio", "cache_ratio", "create_cache_ratio"), converted[1:]):
            row[key] = rate / converted[0]
        row["billing_mode"] = "tiered_expr"
        row["billing_expr"] = token_expression([converted], fields)
        return
    row["model_price"] = usd(row["model_price"], MARKUP, exchange)
    for group, rule in row.get("group_pricing_rule", {}).items():
        if row["group_model_price"][group] != rule["base_price"]:
            raise ValueError("Group price conflict for " + row["model_name"])
        row["group_model_price"][group] = rule["base_price"] = usd(rule["base_price"], MARKUP, exchange)
        dimension = rule.get("dimensions", {})
        if "price" in dimension:
            dimension["price"] = usd(dimension["price"], MARKUP, exchange)
        for resolution, price in dimension.get("resolution_prices", {}).items():
            dimension["resolution_prices"][resolution] = usd(price, MARKUP, exchange)


def merge_zcapi(row, entry, fields, factor):
    name = row["model_name"]
    claude = name.startswith("claude-")
    if name.startswith("gpt-image-") or not name.startswith(("gpt-", "claude-")):
        raise ValueError("Unsupported supplemental family")
    row.update(vendor_id=10 if claude else 3, owner_by="", tags="Chat",
               icon="Claude.Color" if claude else "OpenAI.Color")
    row.setdefault("supported_endpoint_types", ["anthropic", "openai"] if claude else
                   ["openai"])
    for key in ("group_pricing_rule", "group_model_price", "cache_ratio", "create_cache_ratio",
                "billing_mode", "billing_expr"):
        row.pop(key, None)
    tiers = [[usd(rate, factor) for rate in tier] for tier in entry["tiers"]]
    first = tiers[0]
    row.update(quota_type=0, model_price=0, model_ratio=first[0] / 2,
               completion_ratio=first[1] / first[0], cache_ratio=first[2] / first[0],
               create_cache_ratio=first[3] / first[0], billing_mode="tiered_expr",
               billing_expr=token_expression(tiers, fields if claude else fields[:4],
                                             entry.get("long_context_from")))


def billing_expression(row):
    if row.get("billing_expr"):
        return row["billing_expr"]
    price = row.get("group_model_price", {}).get("default", row["model_price"])
    rule = row.get("group_pricing_rule", {}).get("default", {})
    if rule.get("billing_mode") == "per_second":
        terms = [f'u("seconds") * {number(price)}']
        if rule.get("reference_video", {}).get("mode") == "same_output":
            terms.append(f'u("input_video_seconds") * {number(price)}')
        return f'tier("video", {" + ".join(terms)})'
    if row["tags"] == "Music":
        return f'tier("music", u("requests") * {number(price)})'
    return f'tier("request", fixed({number(price)}))'


def supplement_copy(row, translations):
    name = row["model_name"]
    if row.get("description"):
        return
    if name.startswith("claude-"):
        texts = ["Chat via Anthropic Messages and OpenAI Chat Completions.",
                 "支持 Anthropic Messages 和 OpenAI Chat Completions 对话接口。",
                 "支援 Anthropic Messages 和 OpenAI Chat Completions 對話介面。",
                 "Discussion via Anthropic Messages et OpenAI Chat Completions.",
                 "Чат через Anthropic Messages и OpenAI Chat Completions.",
                 "Anthropic Messages と OpenAI Chat Completions で対話できます。",
                 "Trò chuyện qua Anthropic Messages và OpenAI Chat Completions."]
    else:
        row.update(tags="Chat", icon="Gemini.Color" if name.startswith("gemini") else "OpenAI.Color")
        texts = ["Token-based chat via OpenAI Chat Completions.",
                 "兼容 OpenAI Chat Completions，按令牌计费。", "相容 OpenAI Chat Completions，按權杖計費。",
                 "Discussion via OpenAI Chat Completions, facturée par token.",
                 "Чат через OpenAI Chat Completions с оплатой за токены.",
                 "OpenAI Chat Completions に対応し、トークン単位で課金します。",
                 "Trò chuyện qua OpenAI Chat Completions, tính phí theo token."]
    row["description"] = texts[0]
    for lang, text in zip(("zh", "zh-TW", "fr", "ru", "ja", "vi"), texts[1:], strict=True):
        translations[lang]["descriptions"][name] = text


def load_catalog(exchange, purchase_groups):
    catalog = json.loads((ROOT / "catalog.json").read_bytes())
    translations = json.loads((ROOT / "translations.json").read_bytes())
    supplement = json.loads((ROOT / "zcapi.json").read_bytes())
    rows = {row["model_name"]: row for row in catalog["data"]}
    if len(rows) != len(catalog["data"]):
        raise ValueError("Duplicate primary model")
    for name, row in rows.items():
        if name not in supplement["models"]:
            convert_primary(row, exchange)
    for name, entry in supplement["models"].items():
        row = rows.setdefault(name, {"model_name": name, "enable_groups": ["default"]})
        family = name.split("-")[0]
        group = purchase_groups[family]
        factor = MARKUP * amount(supplement["group_ratio"][group])
        merge_zcapi(row, entry, supplement["token_fields"], factor)
    for row in rows.values():
        supplement_copy(row, translations)
        if not set(row["supported_endpoint_types"]) <= catalog["supported_endpoint"].keys():
            raise ValueError("Unknown endpoint")
    catalog["data"] = list(rows.values())
    return catalog, translations


OWNER = "reimport-si:v3"
ZCAPI = "https://api.zcapi.xyz"
IMGS = "https://imgs2api.aiid.edu.kg"
LEO = "https://leo2api.overseasapi.com"
LINGYA = "https://ly2api.overseasapi.com"
FLOW = "https://flow2api.aiid.edu.kg"
VIDEO_PLUGIN = ROOT / "si-video.js"
EXTRA_IMAGES = {"gpt-image-2-4k", "muse-image", "nano-banana-2-lite", "nano-banana-2.1", "nano-banana-3"}


def video_provider(name):
    if name.startswith("sd-"):
        return "lingya", LINGYA
    if name == "omni-flash-1.2":
        return "flow", FLOW
    return "leo", LEO


def discover_zcapi(keys):
    result = {}
    for family in ("gpt", "claude"):
        if not keys.get(family):
            continue
        response = requests.get(ZCAPI + "/v1/models", timeout=20, allow_redirects=False,
                                headers={"Authorization": "Bearer " + keys[family]})
        if response.status_code != 200:
            raise RuntimeError(f"{family} model discovery returned HTTP {response.status_code}")
        result[family] = {item["id"] for item in response.json()["data"]
                          if item["id"].startswith(family + "-")}
    return result


def plan_routes(catalog, inventory, zcapi, channels):
    rows = {row["model_name"]: row for row in catalog["data"]}
    routes = {}
    supplemental = json.loads((ROOT / "zcapi.json").read_bytes())["models"]
    for family, names in zcapi.items():
        for name in names & rows.keys() & supplemental.keys():
            if not name.startswith("gpt-image-"):
                routes[name] = (family, ZCAPI, 14 if family == "claude" else 1, None)
    for name in inventory["image_routes"]:
        if name == "doubao-seedream-5-0-pro-260628":
            name = "seedream-5.0-pro"
        if name in rows and rows[name]["tags"] == "Image":
            routes[name] = ("imgs", IMGS, 1, None)
    # A raw model listing does not prove that an async task will return
    # measured usage. Require the deployed contract and its exact resolution.
    sources = {c["models"]: c for c in channels if c.get("tag") == "reimport-si:v2"
               and c["type"] == 61 and (c.get("base_url") or "").rstrip("/") == LEO and c["status"] == 1}
    for product in inventory["leo"]:
        name, target = product["family"], product["model"]
        channel = sources.get(target)
        if not product["enabled"] or not channel or target not in inventory["leo_models"]:
            continue
        if channel["remark"] != "reimport-si:v2:" + product["version"]:
            continue
        if name not in rows or name in routes or product["kind"] != "video":
            continue
        rule = rows[name].get("group_pricing_rule", {}).get("default", {})
        if rule.get("billing_mode") != "per_second" or rule.get("reference_video"):
            continue
        # Keep existing versioned media-task contracts for these six models.
        if name not in ("wan-3.0", "wan-3.0-prime", "happyhorse-1.1",
                        "hailuo-2.3", "muse-video", "vidu-q4"):
            continue
        if not product["resolutions"] or any(
                r["mode"] != "per_second" or r["reference_mode"] != "off"
                for r in product["resolutions"].values()):
            continue
        routes[name] = ("leo", LEO, 61, target)
    for name, row in rows.items():
        if row["tags"] != "Video" or name in routes:
            continue
        family, base = video_provider(name)
        # Leo's Grok alias currently generates Kling. Require a native route.
        if name == "grok-imagine-video-1.5-preview":
            continue
        source = "flow" if family == "flow" else family + "_routes"
        if name in inventory.get(source, []):
            routes[name] = (family, base, 61, None)
    return routes


def source_coverage(catalog, inventory, zcapi, routes):
    names = {r["model_name"] for r in catalog["data"]}
    candidates = {
        "leo": set(inventory.get("leo_routes", [])) | set(inventory["leo_models"]) | {p["family"] for p in inventory["leo"] if p["enabled"]},
        "lingya": set(inventory.get("lingya_routes", [])) | {p["family"] for p in inventory["lingya"] if p["enabled"]},
        "flow": set(inventory["flow"]),
        "imgs": set(inventory["image_routes"]),
        **zcapi,
    }
    report = {}
    for source, models in candidates.items():
        active = {n for n, route in routes.items() if route[0] == source}
        pending = (models & names) - routes.keys()
        if source == "gpt":
            pending = {n for n in pending if not n.startswith("gpt-image-")}
        report[source] = {"active": sorted(active), "pending": sorted(pending)}
    return report


def channel_specs(catalog, routes):
    specs = {}
    for row in catalog["data"]:
        name = row["model_name"]
        if name not in routes:
            continue
        family, base, kind, target = routes[name]
        group = ",".join(sorted(row["enable_groups"]))
        key = f"{OWNER}:{family}:{group}"
        if kind == 61 and not target:
            key += ":video"
        if name in EXTRA_IMAGES:
            key += ":extended"
        spec = specs.setdefault(key, {"tag": OWNER, "name": key, "type": kind,
                                      "base_url": base, "group": group,
                                      "models": [], "model_mapping": {}})
        spec["models"].append(name)
        if target:
            spec["setting"] = encode({"task_plugin_key": "media-task"})
            spec["model_mapping"][name] = target
        elif kind == 61:
            spec["setting"] = encode({"task_plugin_key": "si-video"})
    for spec in specs.values():
        spec["models"] = ",".join(sorted(spec["models"]))
        spec["model_mapping"] = encode(spec["model_mapping"])
    return specs


class Gateway:
    def __init__(self, base, user, token):
        if not base.startswith("https://") and not base.startswith("http://127.0.0.1:"):
            raise ValueError("Use HTTPS for the gateway")
        self.base = base.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({"Authorization": "Bearer " + token, "New-Api-User": str(user)})

    def call(self, method, path, body=None):
        response = self.session.request(method, self.base + path, json=body, timeout=35,
                                        allow_redirects=False)
        if response.status_code != 200 or not response.json().get("success"):
            if self.base.startswith("http://127.0.0.1:") and response.status_code == 200:
                print(response.json().get("message"))
            raise RuntimeError(f"{method} {path} failed (HTTP {response.status_code})")
        return response.json().get("data")

    def all(self, path):
        items = []
        for page in range(1, 101):
            result = self.call("GET", f"{path}?p={page}&page_size=100")
            items.extend(result["items"])
            if len(items) >= result["total"]:
                return items
        raise ValueError("Incomplete gateway inventory")

    def options(self):
        return {item["key"]: item["value"] for item in self.call("GET", "/api/option/")}


def import_options(catalog, translations):
    result = {"GroupRatio": encode(catalog["group_ratio"]),
              "UserUsableGroups": encode(catalog["usable_group"]),
              "AutoGroups": encode(catalog["auto_groups"]),
              "model_square_setting.sort_models": encode([row["model_name"] for row in catalog["data"]])}
    for lang, copy in translations.items():
        result["IAPICatalogLocale_" + lang] = encode(copy)
    result[CATALOG] = encode({k: catalog[k] for k in ("data", "supported_endpoint", "vendors", "pricing_version")})
    if max(len(value.encode()) for value in result.values()) > 65535:
        raise ValueError("Catalog exceeds the portable option size")
    return result


def price_updates(catalog, routes, snapshot):
    entries = {item["model_name"]: item for item in snapshot["entries"]}
    changes = []
    rows = {row["model_name"]: row for row in catalog["data"]}
    for name, row in rows.items():
        route = routes.get(name)
        if not route and row["tags"] in ("Music", "Video"):
            # Usage facts cannot be priced until there is a compatible route.
            continue
        target = (route and route[3]) or name
        old = entries.get(target, {"version": snapshot["empty_version"], "configured": {}})
        before = old["configured"]
        expression = billing_expression(row)
        desired = {**before, MODE: "tiered_expr", EXPR: expression}
        if route and route[2] == 61 and not route[3]:
            key = "billing_setting.plugin_billing_expr"
            desired[key] = {**before.get(key, {}), "si-video": expression}
        if target != name:
            if "seconds" not in old.get("usage_schema", {}):
                raise ValueError("Missing verified usage for " + name)
            resolutions = old["usage_schema"]["resolution"].get("enum", [])
            # A merged product can accept a resolution other than its default.
            # Bill measured output at that resolution's own published price.
            for resolution in sorted(resolutions):
                variant = rows.get(f"{name}-{resolution}")
                if not variant:
                    continue
                leaf = billing_expression(variant).replace('"video"', encode(resolution))
                expression = f'u("resolution") == {encode(resolution)} ? {leaf} : ({expression})'
            desired[EXPR] = expression
            key = "billing_setting.plugin_billing_expr"
            desired[key] = {**before.get(key, {}), "media-task": expression}
        if desired != before:
            changes.append({"model_name": target, "expected_version": old["version"],
                            "pricing": desired, "before": before})
    return changes


def prepare(si, inventory, keys, purchase_groups):
    options = si.options()
    catalog, translations = load_catalog(options["USDExchangeRate"], purchase_groups)
    channels = si.all("/api/channel/")
    zcapi = discover_zcapi(keys)
    routes = plan_routes(catalog, inventory, zcapi, channels)
    specs = channel_specs(catalog, routes)
    existing = {channel["name"]: channel for channel in channels if channel.get("tag") == OWNER}
    for channel in channels:
        if channel.get("tag") != OWNER and set(channel["models"].split(",")) & routes.keys():
            raise ValueError(f"Unmanaged channel collision on {channel['id']}")
    for name, previous in existing.items():
        if name not in specs or any(previous.get(k) != v for k, v in specs[name].items()):
            raise ValueError("Managed channel changed, review before updating " + name)
    settings = import_options(catalog, translations)
    before = {key: options.get(key, "") for key in settings if options.get(key) != settings[key]}
    snapshot = si.call("GET", "/api/option/model_pricing")
    pricing = price_updates(catalog, routes, snapshot)
    # Reprice active aliases atomically with their targets. Newly staged
    # channels need to be enabled before the gateway can resolve the alias.
    if any(c["type"] == 61 for c in existing.values()):
        pricing.extend(alias_price_updates(si, routes, pricing))
    return {"catalog": catalog, "options": {k: settings[k] for k in before}, "before": before,
            "sources": source_coverage(catalog, inventory, zcapi, routes),
            "prices": pricing, "routes": routes, "channels": specs,
            "existing": {k: c["id"] for k, c in existing.items()}}


def verify_prices(si, changes):
    entries = {e["model_name"]: e for e in si.call("GET", "/api/option/model_pricing")["entries"]}
    for change in changes:
        entry = entries[change["model_name"]]
        if entry["configured"] != change["pricing"]:
            raise ValueError("Pricing readback differs for " + change["model_name"])
        change["applied_version"] = entry["version"]


def alias_price_updates(si, routes, pending=()):
    # Alias schemas become available only after the channel is enabled.
    # Discovery checks pricing on the public ID, settlement on the target.
    aliases = {n: route[3] for n, route in routes.items() if route[3]}
    if not aliases:
        return []
    query = urlencode({"model": [*aliases, *aliases.values()]}, doseq=True)
    snapshot = si.call("GET", "/api/option/model_pricing?" + query)
    entries = {e["model_name"]: e for e in snapshot["entries"]}
    updates = {item["model_name"]: item["pricing"] for item in pending}
    changes = []
    for name, target in aliases.items():
        entry = entries[name]
        pricing = entries[target]["configured"]
        schema = entry.get("usage_schema", {})
        if "seconds" not in schema or schema != entries[target].get("usage_schema"):
            raise ValueError("Unverified usage schema for " + name)
        previous = {key: pricing[key] for key in (MODE, EXPR)}
        desired = {key: updates.get(target, pricing)[key] for key in (MODE, EXPR)}
        if entry["configured"] == desired:
            continue
        if entry["configured"] and entry["configured"] != previous:
            raise ValueError("Existing alias pricing differs for " + name)
        changes.append({"model_name": name, "expected_version": entry["version"],
                        "pricing": desired, "before": entry["configured"]})
    return changes


def install_video_plugin(si, history, save, artifact):
    source = artifact.read_bytes()
    if source != VIDEO_PLUGIN.read_bytes():
        raise ValueError("Video artifact differs from the reviewed source")
    plugins = {p["meta"]["key"]: p for p in si.call("GET", "/api/plugin/task")}
    if "si-video" in plugins:
        installed = si.call("GET", "/api/plugin/task/si-video")
        if installed["source"].encode() != source or not installed["plugin"]["enabled"]:
            raise ValueError("Unexpected installed video plugin")
        return
    for key in ("hailuo",):
        plugin = plugins.get(key)
        if plugin and plugin["enabled"]:
            if plugin["channel_count"] or plugin["in_flight_count"]:
                raise ValueError("In-use conflicting plugin: " + key)
            history.setdefault("disabled", []).append(key)
            save()
            si.call("POST", f"/api/plugin/task/{key}/status", {"enabled": False})
    history["plugin_hash"] = hashlib.sha256(source).hexdigest()
    save()
    si.call("POST", "/api/plugin/task", {"source": source.decode(), "enabled": True,
            "remark": OWNER, "sourceSha256": history["plugin_hash"]})
    installed = si.call("GET", "/api/plugin/task/si-video")
    if installed["source"].encode() != source or not installed["plugin"]["enabled"]:
        raise ValueError("Video plugin verification failed")


def apply(si, plan, keys, journal, artifact=None):
    # Save a rollback record before any write. No channel keys, session data or
    # unrelated site settings are included in the journal.
    history = {"before": plan["before"], "after": plan["options"], "prices": list(plan["prices"]),
               "created": {}, "metadata": []}

    def write_prices(changes):
        si.call("PATCH", "/api/option/model_pricing", {"changes": [
            {k: change[k] for k in ("model_name", "pricing", "expected_version")}
            for change in changes]})
        verify_prices(si, changes)
        save()

    def save():
        tmp = journal.with_suffix(".tmp")
        tmp.write_text(encode(history), encoding="utf-8")
        tmp.replace(journal)

    if journal.exists():
        raise ValueError("Refusing to replace a rollback journal")
    direct = {m for m, r in plan["routes"].items() if r[2] == 61 and not r[3]}
    if direct and not artifact:
        raise ValueError("Provide the verified si-video.js workflow artifact")
    save()
    if direct:
        install_video_plugin(si, history, save, artifact)
        models = si.call("GET", "/api/plugin/task/si-video")["meta"]["models"]
        if direct.difference(models):
            raise ValueError("Missing video preset")
    for name, spec in plan["channels"].items():
        if name in plan["existing"]:
            continue
        family = name.split(":")[2]
        created = si.call("POST", "/api/channel/", {"mode": "single", "channel": {
            **spec, "status": 2, "key": keys[family]}})
        history["created"][name] = created["id"]
        save()
        if si.call("GET", "/api/channel/" + str(created["id"]))["status"] != 2:
            raise ValueError("Channel was not staged disabled")
    if plan["prices"]:
        write_prices(plan["prices"])
    catalog = plan["catalog"]
    vendors = {v["name"]: v["id"] for v in si.all("/api/vendors/")}
    originals = {m["model_name"]: m for m in si.all("/api/models/")}
    for row in catalog["data"]:
        name = row["model_name"]
        if name not in plan["routes"]:
            continue
        vendor = next(v for v in catalog["vendors"] if v["id"] == row["vendor_id"])
        if vendor["name"] not in vendors:
            added = si.call("POST", "/api/vendors/", {"name": vendor["name"], "icon": vendor["icon"], "status": 1})
            vendors[vendor["name"]] = added["id"]
        endpoints = row["supported_endpoint_types"]
        family = plan["routes"][name][0]
        if row["tags"] == "Video":
            endpoints = ["openai-video"]
        if family == "gpt":
            endpoints = ["openai"]
        meta = {"model_name": name, "status": 1, "name_rule": 0, "sync_official": 0,
                "vendor_id": vendors[vendor["name"]], "icon": row["icon"],
                "tags": row["tags"], "description": row["description"],
                "endpoints": encode({k: catalog["supported_endpoint"][k] for k in endpoints})}
        old = originals.get(name)
        if old:
            if any(old.get(k) != v for k, v in meta.items()):
                raise ValueError("Metadata already exists and differs for " + name)
            continue
        added = si.call("POST", "/api/models/", meta)
        history["metadata"].append({"id": added["id"], "name": name})
        save()
    for key, value in plan["options"].items():
        if key != CATALOG:
            si.call("PUT", "/api/option/", {"key": key, "value": value})
    for name, channel_id in history["created"].items():
        si.call("POST", f"/api/channel/{channel_id}/status", {"status": 1})
        config = si.call("GET", f"/api/channel/{channel_id}")
        if config["status"] != 1 or config["models"] != plan["channels"][name]["models"]:
            raise ValueError("Channel readback differs for " + name)
    try:
        aliases = alias_price_updates(si, plan["routes"])
        if aliases:
            history["prices"].extend(aliases)
            save()
            write_prices(aliases)
    except Exception:
        for name, channel_id in history["created"].items():
            if plan["channels"][name]["type"] == 61:
                si.call("POST", f"/api/channel/{channel_id}/status", {"status": 2})
        raise
    if CATALOG in plan["options"]:
        si.call("PUT", "/api/option/", {"key": CATALOG, "value": plan["options"][CATALOG]})
    current = si.options()
    for key, value in plan["options"].items():
        if current.get(key) != value:
            raise ValueError("Option readback differs for " + key)
    history["complete"] = True
    save()


def rollback(si, journal):
    history = json.loads(journal.read_bytes())
    options = si.options()
    for key, value in history["after"].items():
        if options.get(key, "") not in (value, history["before"][key]):
            raise ValueError("Setting changed since import: " + key)
    for name, channel_id in history["created"].items():
        channel = si.call("GET", f"/api/channel/{channel_id}")
        if channel["name"] != name or channel["tag"] != OWNER:
            raise ValueError("Channel ownership changed")
        si.call("POST", f"/api/channel/{channel_id}/status", {"status": 2})
    changes = []
    entries = {e["model_name"]: e for e in si.call("GET", "/api/option/model_pricing")["entries"]}
    for item in history["prices"]:
        name = item["model_name"]
        current = entries.get(name, {"configured": {}})
        if current["configured"] == item["before"]:
            continue
        if current["configured"] != item["pricing"] or current["version"] != item.get("applied_version", current["version"]):
            raise ValueError("Pricing changed since import: " + name)
        changes.append({"model_name": name, "pricing": item["before"], "expected_version": current["version"]})
    if changes:
        si.call("PATCH", "/api/option/model_pricing", {"changes": changes})
    for key, value in reversed(history["before"].items()):
        if options.get(key, "") != value:
            si.call("PUT", "/api/option/", {"key": key, "value": value})
    for meta in history["metadata"]:
        if si.call("GET", "/api/models/" + str(meta["id"]))["model_name"] == meta["name"]:
            si.call("PUT", "/api/models/?status_only=true", {"id": meta["id"], "status": 0})
    if history.get("plugin_hash") and any(p["meta"]["key"] == "si-video" for p in si.call("GET", "/api/plugin/task")):
        plugin = si.call("GET", "/api/plugin/task/si-video")
        if hashlib.sha256(plugin["source"].encode()).hexdigest() != history["plugin_hash"]:
            raise ValueError("Video plugin changed since import")
        si.call("POST", "/api/plugin/task/si-video/status", {"enabled": False})
    for key in history.get("disabled", []):
        si.call("POST", f"/api/plugin/task/{key}/status", {"enabled": True})



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, help="3.5 pre read-only inventory export")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--journal", type=Path)
    parser.add_argument("--video-artifact", type=Path)
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    si = Gateway(os.environ["NEWAPI_SI_BASE"], os.environ["NEWAPI_SI_USER_ID"], os.environ["NEWAPI_SI_TOKEN"])
    if args.apply and not args.journal:
        parser.error("--apply requires --journal")
    if args.rollback:
        if not args.apply:
            parser.error("--rollback requires --apply")
        rollback(si, args.journal)
        return
    if not args.inventory:
        parser.error("--inventory is required")
    keys = {k: os.getenv(env) for k, env in {"leo": "LEO_API_KEY", "imgs": "IMGS_API_KEY",
            "lingya": "LINGYA_API_KEY", "flow": "FLOW2API_API_KEY",
            "gpt": "ZCAPI_GPT_KEY", "claude": "ZCAPI_CLAUDE_KEY"}.items()}
    plan = prepare(si, json.loads(args.inventory.read_bytes()), keys, PURCHASE_GROUPS)
    print(encode({"models": len(plan["catalog"]["data"]), "sources": plan["sources"],
                  "prices": len(plan["prices"]), "settings": list(plan["options"])}))
    if args.apply:
        if any(not keys[route[0]] for route in plan["routes"].values()):
            raise ValueError("Missing source API keys")
        apply(si, plan, keys, args.journal, args.video_artifact)


if __name__ == "__main__":
    main()
