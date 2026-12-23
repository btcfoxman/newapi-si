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
    if row["tags"] == "3D":
        return f'tier("request", u("requests") * {number(price)})'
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
        if row["tags"] == "Video" and row["supported_endpoint_types"] != ["openai-video"]:
            raise ValueError("Unsupported public video protocol for " + row["model_name"])
        if not set(row["supported_endpoint_types"]) <= catalog["supported_endpoint"].keys():
            raise ValueError("Unknown endpoint")
    catalog["data"] = list(rows.values())
    return catalog, translations


OWNER = "reimport-si:v4"
ZCAPI = "https://api.zcapi.xyz"
IMGS = "https://imgs2api.aiid.edu.kg"
LEO = "https://leo2api.overseasapi.com"
LINGYA = "https://ly2api.overseasapi.com"
FLOW = "https://flow2api.aiid.edu.kg"
TRIPO_MODELS = frozenset(("sd3d-3.0", "tripo-p2", "tripo-v3.1", "hyper-rodin-2.5"))
TRIPO_SHA256 = "d72d43eefcbc3ab4ed31aa157dbb0a3080fcbb6d63a21294e4009a79e811f240"
TRIPO_V2_SHA256 = "a4783bd8a25cb475f62edb64310f7a62303d73d8d33b7102fac1259ac74f0dae"
TRIPO_V1_SHA256 = "360e572b2b9e55047f1fefcc9dd7d05351c30a0d22bea40a32fbde878cb2cb30"
TRIPO_KEY = "byaiden_tripo"
VIDEO_PLUGIN = ROOT / "si-video.js"
# Public IDs with verified Leo media-task contracts. Pin the actual source
# and revision independently of gateway channel history and inventory order.
LEO_CONTRACTS = {
    "hailuo-2.3": ("hailuo-2.3-gc", "afea4ba7eacdae629f3b4f1d"),
    "happyhorse-1.1": ("happyhorse-1.1-jkn", "e26bfdb4fab1762606bebd6f"),
    "muse-video": ("muse-video-nvt", "e9ded7189ba2c73389f51b99"),
    "vidu-q4": ("vidu-q4-ked", "e2f837c4ae6d515dd19204c6"),
    "wan-3.0": ("wan-3.0-jkn", "ec2bc324acef6a85b641048f"),
    "wan-3.0-prime": ("wan-3.0-prime-jkn", "cb069cb65a7ecaefaf9b2d51"),
}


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


def plan_routes(catalog, inventory, zcapi):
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
    for name in TRIPO_MODELS.intersection(inventory["leo_models"], rows):
        routes[name] = ("leo", LEO, 61, None)
    for product in inventory["leo"]:
        name, target = product["family"], product["model"]
        if not product["enabled"] or target not in inventory["leo_models"]:
            continue
        if LEO_CONTRACTS.get(name) != (target, product["version"]):
            continue
        if name not in rows or name in routes or product["kind"] != "video":
            continue
        rule = rows[name].get("group_pricing_rule", {}).get("default", {})
        if rule.get("billing_mode") != "per_second" or rule.get("reference_video"):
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
        if name in LEO_CONTRACTS or name == "grok-imagine-video-1.5-preview":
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
        if row["enable_groups"] != ["default"]:
            raise ValueError("Unexpected public group for " + name)
        tag = "zc" if family in PURCHASE_GROUPS else family
        key = family
        if tag == "zc":
            key = "zc / GPT" if family == "gpt" else "zc / Claude"
        elif family == "leo":
            key = "leo / tripo" if name in TRIPO_MODELS else "leo / media-task" if target else "leo / si-video"
        spec = specs.setdefault(key, {"tag": tag, "remark": OWNER, "name": key, "type": kind,
                                      "base_url": base, "group": "default",
                                      "models": [], "model_mapping": {}})
        spec["models"].append(name)
        if target:
            spec["setting"] = encode({"task_plugin_key": "media-task"})
            spec["model_mapping"][name] = target
        elif kind == 61:
            spec["setting"] = encode({"task_plugin_key": TRIPO_KEY if name in TRIPO_MODELS else "si-video"})
    for spec in specs.values():
        spec["models"] = ",".join(sorted(spec["models"]))
        spec["model_mapping"] = encode(spec["model_mapping"])
    return specs


def consolidation_plan(channels, specs, inventory):
    """Match only owned rows. Never infer a detachable channel from its ID."""
    targets = {m: name for name, spec in specs.items() for m in spec["models"].split(",")}
    sources = {p["model"] for p in inventory["leo"]}
    existing, legacy, split = {}, {}, {}
    for channel in channels:
        tag, name = channel.get("tag"), channel["name"]
        models = set(channel["models"].split(","))
        if tag == "reimport-si:v2":
            target = channel["models"]
            if (target not in sources or name != tag + ":" + target or target in targets
                    or channel["type"] != 61 or channel["base_url"] != LEO
                    or not (channel.get("remark") or "").startswith(tag + ":")):
                raise ValueError("Unrecognized v2 channel " + str(channel["id"]))
            legacy[channel["id"]] = target
            continue
        if channel.get("remark") == OWNER:
            existing[name] = channel["id"]
            continue
        if tag != "reimport-si:v3":
            raise ValueError("Unexpected channel outside the managed inventory")
        matches = {targets.get(model) for model in models}
        if len(matches) != 1 or None in matches:
            raise ValueError("Cannot preserve routing for " + name)
        dest = matches.pop()
        spec = specs[dest]
        family = {"zc / GPT": "gpt", "zc / Claude": "claude"}.get(dest, spec["tag"])
        expected = f"{tag}:{family}:{channel['group']}"
        if spec.get("setting") == encode({"task_plugin_key": "si-video"}):
            expected += ":video"
        if (name != expected and not (family == "imgs" and name == expected + ":extended")
                or "default" not in channel["group"].split(",")
                or any(channel.get(k) != spec.get(k) for k in ("type", "base_url", "setting"))
                or json.loads(channel["model_mapping"]) != json.loads(spec["model_mapping"])):
            raise ValueError("Unexpected v3 configuration for " + name)
        split.setdefault(dest, []).append(channel)

    updates, retire = {}, list(legacy)
    for name, spec in specs.items():
        rows = split.get(name, [])
        if name not in existing:
            if any(c["status"] != 1 for c in rows):
                raise ValueError("Unexpected disabled source for " + name)
            if {m for c in rows for m in c["models"].split(",")} != set(spec["models"].split(",")):
                raise ValueError("Upstream coverage changed for " + name)
            primary = next((c for c in rows if c["group"] == "default" and
                            not c["name"].endswith(":extended")), None)
            if not primary:
                raise ValueError("No default channel for " + name)
            updates[name] = primary["id"]
        retire.extend(c["id"] for c in rows if c["id"] != updates.get(name))
    return {"updates": updates, "retire": retire, "legacy": sorted(set(legacy.values()))}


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
            if self.base.startswith("http://127.0.0.1:"):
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
              "group_ratio_setting.group_ratio": encode(catalog["group_ratio"]),
              "GroupGroupRatio": "{}", "group_ratio_setting.group_group_ratio": "{}",
              "TopupGroupRatio": encode(catalog["group_ratio"]),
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
        if not route and row["tags"] in ("Music", "Video", "3D"):
            # Usage facts cannot be priced until there is a compatible route.
            continue
        target = (route and route[3]) or name
        old = entries.get(target, {"version": snapshot["empty_version"], "configured": {}})
        before = old["configured"]
        expression = billing_expression(row)
        desired = {**before, MODE: "tiered_expr", EXPR: expression}
        if route and route[2] == 61 and not route[3]:
            key = "billing_setting.plugin_billing_expr"
            desired[key] = {**before.get(key, {}), (TRIPO_KEY if name in TRIPO_MODELS else "si-video"): expression}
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


def prepare(si, inventory, keys, purchase_groups, *, consolidate=False):
    options = si.options()
    catalog, translations = load_catalog(options["USDExchangeRate"], purchase_groups)
    channels = si.all("/api/channel/")
    zcapi = discover_zcapi(keys)
    routes = plan_routes(catalog, inventory, zcapi)
    # The square uses the advertised endpoints for cards, filters and details.
    # Keep pending videos in the catalog without advertising a submission path.
    for row in catalog["data"]:
        if row["tags"] in {"Video", "3D"} and row["model_name"] not in routes:
            row["supported_endpoint_types"] = []
    specs = channel_specs(catalog, routes)
    existing = {c["name"]: c for c in channels if c.get("remark") == OWNER}
    if len(existing) != sum(c.get("remark") == OWNER for c in channels):
        raise ValueError("Duplicate managed channel")
    for channel in channels:
        if channel.get("tag") in ("reimport-si:v2", "reimport-si:v3"):
            if not consolidate:
                raise ValueError("Run --consolidate to migrate legacy channels first")
            continue
        if channel.get("remark") != OWNER and set(channel["models"].split(",")) & routes.keys():
            raise ValueError(f"Unmanaged channel collision on {channel['id']}")
    for name, previous in existing.items():
        if (name not in specs or previous["status"] != 1
                or any(previous.get(k) != v for k, v in specs[name].items())):
            raise ValueError("Managed channel changed, review before updating " + name)
    settings = import_options(catalog, translations)
    before = {key: options.get(key, "") for key in settings if options.get(key) != settings[key]}
    snapshot = si.call("GET", "/api/option/model_pricing")
    pricing = price_updates(catalog, routes, snapshot)
    # Reprice active aliases atomically with their targets. Newly staged
    # channels need to be enabled before the gateway can resolve the alias.
    if any(c["name"] in ("leo / media-task", "reimport-si:v3:leo:default") for c in channels):
        pricing.extend(alias_price_updates(si, routes, pricing))
    migration = consolidation_plan(channels, specs, inventory) if consolidate else None
    return {"catalog": catalog, "options": {k: settings[k] for k in before}, "before": before,
            "migration": migration,
            "sources": source_coverage(catalog, inventory, zcapi, routes),
            "prices": pricing, "routes": routes, "channels": specs,
            "existing": {k: c["id"] for k, c in existing.items()}}


def consolidate_channels(si, plan):
    """One-way v2/v3 cutover. Reuse credentials in place, never export them."""
    migration = plan["migration"]
    if not migration or plan["prices"]:
        raise ValueError("Consolidation requires a matching price configuration")
    specs = plan["channels"]
    ids = migration["retire"]
    aliases = {r[3] for r in plan["routes"].values() if r[3]}
    legacy = set(migration["legacy"])
    meta = si.all("/api/models/")
    obsolete = [m["id"] for m in meta if m["model_name"] in legacy - aliases and m["name_rule"] == 0]
    retained = [m["id"] for m in meta if m["model_name"] in legacy & aliases and m["name_rule"] == 0]
    for name, channel_id in migration["updates"].items():
        si.call("PUT", "/api/channel/", {"id": channel_id, **specs[name]})
    current = {c["id"]: c for c in si.all("/api/channel/")}
    for name, channel_id in {**plan["existing"], **migration["updates"]}.items():
        row = current[channel_id]
        if row["status"] != 1 or any(row.get(k) != v for k, v in specs[name].items()):
            raise ValueError("Consolidated channel differs for " + name)
    if ids:
        si.call("POST", "/api/channel/status/batch", {"ids": ids, "status": 2})
        if any(c["id"] in ids and c["status"] != 2 for c in si.all("/api/channel/")):
            raise ValueError("Legacy channels still enabled")
        if any(p["in_flight_count"] for p in si.call("GET", "/api/plugin/task")):
            raise ValueError("Drain tasks before removing channels and run consolidation again")
    if alias_price_updates(si, plan["routes"]):
        raise ValueError("Alias prices changed during consolidation")
    for key, value in plan["options"].items():
        si.call("PUT", "/api/option/", {"key": key, "value": value})
    options = si.options()
    if any(options.get(k) != v for k, v in plan["options"].items()):
        raise ValueError("Consolidated options differ")
    catalog = {r["model_name"]: r for r in plan["catalog"]["data"]}
    for model in meta:
        if model["model_name"] == "happyhorse-1.0" and "stable" in model.get("description", ""):
            si.call("PUT", "/api/models/", {**model, "description": catalog["happyhorse-1.0"]["description"]})
    if ids:
        # Check public routing after disabling old rows, before irreversible deletion.
        listing = si.session.get(si.base + "/api/pricing", timeout=30, allow_redirects=False).json()
        if (not listing["success"] or set(listing["usable_group"]) != {"default"}
                or {r["model_name"] for r in listing["data"] if r["available"]} != set(plan["routes"])):
            raise ValueError("Public model coverage differs after consolidation")
        if si.call("POST", "/api/channel/batch", {"ids": ids}) != len(ids):
            raise ValueError("Incomplete legacy channel deletion")
    # Six media aliases still settle against their pinned upstream IDs.
    for selected, drop_prices in ((obsolete, True), (retained, False)):
        if selected:
            si.call("POST", "/api/models/delete", {"model_ids": selected, "remove_pricing": drop_prices})
    clear_legacy_overrides(si, legacy - aliases)


def clear_legacy_overrides(si, retired):
    # Metadata deletion removes prices keyed by name, but plugin overrides
    # are stored under <plugin>::<name>. Clear only owned orphan entries.
    if not retired:
        return
    path = "/api/option/model_pricing"
    query = urlencode({"model": sorted(retired)}, doseq=True)
    changes = []
    for entry in si.call("GET", path + "?" + query)["entries"]:
        name, pricing = entry["model_name"], entry["configured"]
        if name not in retired or not pricing:
            continue
        key = "billing_setting.plugin_billing_expr"
        if set(pricing) != {key} or set(pricing[key]) not in ({"media-task"}, {"sunoapi"}):
            raise ValueError("Unexpected remaining pricing for " + name)
        changes.append({"model_name": name, "expected_version": entry["version"], "pricing": {}})
    if changes:
        si.call("PATCH", path, {"changes": changes})
        if any(e["configured"] for e in si.call("GET", path + "?" + query)["entries"]
               if e["model_name"] in retired):
            raise ValueError("Legacy pricing cleanup incomplete")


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


def install_tripo(si, history, save, artifact):
    if not artifact or hashlib.sha256(artifact.read_bytes()).hexdigest() != TRIPO_SHA256:
        raise ValueError("Provide the verified community Tripo artifact from Actions")
    source = artifact.read_text(encoding="utf8")
    url = "/api/plugin/task/" + TRIPO_KEY
    if any(row["meta"]["key"] == TRIPO_KEY for row in si.call("GET", "/api/plugin/task")):
        old = si.call("GET", url)
        if old["source"] != source:
            from prepare_tripo import DIGEST
            state = next(p for p in si.call("GET", "/api/plugin/task") if p["meta"]["key"] == TRIPO_KEY)
            digest = hashlib.sha256(old["source"].encode()).hexdigest()
            upgrade = digest in (TRIPO_V1_SHA256, TRIPO_V2_SHA256) and set(old["meta"]["models"]) == TRIPO_MODELS
            if ((not upgrade and (digest != DIGEST or state["channel_count"]))
                    or state["in_flight_count"] or state["channel_count"] > 1):
                raise ValueError("Review installed Tripo version or active channels before switching")
            history["tripo_prior"] = old["meta"]["version"]
            save()
            upload = si.call("PUT", "/api/plugin/task", {"source": source, "enabled": True,
                "remark": OWNER, "sourceSha256": TRIPO_SHA256})
            if not upload["plugin"]["active"]:
                si.call("POST", url + "/activate", {"version": upload["plugin"]["version"]})
        if not si.call("GET", url)["plugin"]["enabled"]:
            history["tripo_enabled"] = True
            save()
            si.call("POST", url + "/status", {"enabled": True})
    else:
        history["tripo_enabled"] = True
        save()
        si.call("POST", "/api/plugin/task", {"source": source, "enabled": True,
                "remark": OWNER, "sourceSha256": TRIPO_SHA256})
    installed = si.call("GET", url)
    if installed["source"] != source or not installed["plugin"]["enabled"] or set(installed["meta"]["models"]) != TRIPO_MODELS:
        raise ValueError("Tripo plugin verification failed")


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
    for key in ("hailuo", "kling"):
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


def can_upgrade_seed3d(old, target):
    """Only migrate the known description and add the new view endpoint."""
    if target["model_name"] != "sd3d-3.0" or old.get("description") not in (
            target["description"], "sd3d-3.0 generates a textured GLB from one image."):
        return False
    key = "endpoints" if "endpoints" in target else "supported_endpoint_types"
    expected = target[key]
    if key == "endpoints":
        previous = encode({k: v for k, v in json.loads(expected).items() if k != "tripo-multiview"})
    else:
        previous = [k for k in expected if k != "tripo-multiview"]
    return old.get(key) in (expected, previous) and all(
        old.get(k) == v for k, v in target.items() if k not in ("description", key))


def apply(si, plan, keys, journal, artifact=None, tripo_artifact=None):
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
    direct = {m for m, r in plan["routes"].items() if r[2] == 61 and not r[3]} - TRIPO_MODELS
    if direct and not artifact:
        raise ValueError("Provide the verified si-video.js workflow artifact")
    save()
    if TRIPO_MODELS.intersection(plan["routes"]):
        install_tripo(si, history, save, tripo_artifact)
    if direct:
        install_video_plugin(si, history, save, artifact)
        models = si.call("GET", "/api/plugin/task/si-video")["meta"]["models"]
        if direct.difference(models):
            raise ValueError("Missing video preset")
    for name, spec in plan["channels"].items():
        if name in plan["existing"]:
            continue
        family = plan["routes"][spec["models"].split(",")[0]][0]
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
        if family == "gpt":
            endpoints = ["openai"]
        meta = {"model_name": name, "status": 1, "name_rule": 0, "sync_official": 0,
                "vendor_id": vendors[vendor["name"]], "icon": row["icon"],
                "tags": row["tags"], "description": row["description"],
                "endpoints": encode({k: catalog["supported_endpoint"][k] for k in endpoints})}
        old = originals.get(name)
        if old:
            if name == "sd3d-3.0" and any(old.get(k) != v for k, v in meta.items()) and can_upgrade_seed3d(old, meta):
                history["seed3d_metadata"] = {"id": old["id"],
                    "before": {k: old[k] for k in ("description", "endpoints")},
                    "after": {k: meta[k] for k in ("description", "endpoints")}}
                save()
                si.call("PUT", "/api/models/", {**meta, "id": old["id"]})
                old = si.call("GET", "/api/models/" + str(old["id"]))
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
        if channel["name"] != name or channel.get("remark") != OWNER:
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
    if item := history.get("seed3d_metadata"):
        current = si.call("GET", "/api/models/" + str(item["id"]))
        actual = {k: current.get(k) for k in item["after"]}
        if current["model_name"] != "sd3d-3.0" or actual not in (item["before"], item["after"]):
            raise ValueError("Seed3D metadata changed since import")
        if actual == item["after"]:
            si.call("PUT", "/api/models/", {**current, **item["before"]})
    if item := history.get("seed3d_description"):
        current = si.call("GET", "/api/models/" + str(item["id"]))
        if current["model_name"] != "sd3d-3.0" or current["description"] not in (item["before"], item["after"]):
            raise ValueError("Seed3D metadata changed since import")
        if current["description"] == item["after"]:
            si.call("PUT", "/api/models/", {**current, "description": item["before"]})
    for meta in history["metadata"]:
        if si.call("GET", "/api/models/" + str(meta["id"]))["model_name"] == meta["name"]:
            si.call("PUT", "/api/models/?status_only=true", {"id": meta["id"], "status": 0})
    if history.get("tripo_enabled") and any(p["meta"]["key"] == TRIPO_KEY for p in si.call("GET", "/api/plugin/task")):
        url = "/api/plugin/task/" + TRIPO_KEY
        if hashlib.sha256(si.call("GET", url)["source"].encode()).hexdigest() != TRIPO_SHA256:
            raise ValueError("Tripo plugin changed since import")
        si.call("POST", url + "/status", {"enabled": False})
    if history.get("tripo_prior"):
        url = "/api/plugin/task/" + TRIPO_KEY
        active = si.call("GET", url)
        if hashlib.sha256(active["source"].encode()).hexdigest() == TRIPO_SHA256:
            si.call("POST", url + "/activate", {"version": history["tripo_prior"]})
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
    parser.add_argument("--consolidate", action="store_true",
                        help="Migrate v2/v3 to upstream tags and delete superseded rows without a journal")
    parser.add_argument("--journal", type=Path)
    parser.add_argument("--video-artifact", type=Path)
    parser.add_argument("--tripo-artifact", type=Path)
    parser.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    si = Gateway(os.environ["NEWAPI_SI_BASE"], os.environ["NEWAPI_SI_USER_ID"], os.environ["NEWAPI_SI_TOKEN"])
    if args.consolidate and (args.rollback or args.journal):
        parser.error("--consolidate is irreversible and does not use a journal")
    if args.apply and not args.journal and not args.consolidate:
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
    plan = prepare(si, json.loads(args.inventory.read_bytes()), keys, PURCHASE_GROUPS,
                   consolidate=args.consolidate)
    print(encode({"models": len(plan["catalog"]["data"]), "sources": plan["sources"],
                  "channels": list(plan["channels"]), "migration": plan["migration"],
                  "prices": len(plan["prices"]), "settings": list(plan["options"])}))
    if args.consolidate:
        if args.apply:
            consolidate_channels(si, plan)
        return
    if args.apply:
        if any(not keys[route[0]] for route in plan["routes"].values()):
            raise ValueError("Missing source API keys")
        apply(si, plan, keys, args.journal, args.video_artifact, args.tripo_artifact)


if __name__ == "__main__":
    main()
