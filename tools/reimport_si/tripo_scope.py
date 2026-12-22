"""Add only the Canvas 3D products to an existing IAPI v5 catalog."""
import hashlib
import json
import reimport_si as r


def scoped_plan(si):
    opts = si.options()
    source, translations = r.load_catalog(opts["USDExchangeRate"], r.PURCHASE_GROUPS)
    current = json.loads(opts[r.CATALOG])
    rows = [row for row in source["data"] if row["model_name"] in r.TRIPO_MODELS]
    assert len(rows) == len(r.TRIPO_MODELS) == 4
    existing = {row["model_name"]: row for row in current["data"]}
    changed = {}
    updated = False
    for row in rows:
        vendor = next(v for v in source["vendors"] if v["id"] == row["vendor_id"])
        match = next((v for v in current["vendors"] if v["name"] == vendor["name"] and
                      v["id"] == vendor["id"]), None)
        if not match:
            match = next((v for v in current["vendors"] if v["name"] == vendor["name"]), None)
        if not match:
            match = {**vendor, "id": 1 + max(v["id"] for v in current["vendors"])}
            current["vendors"].append(match)
        row["vendor_id"] = match["id"]
        name = row["model_name"]
        if name in existing and existing[name] != row:
            if (name != "sd3d-3.0" or existing[name].get("description") != "sd3d-3.0 generates a textured GLB from one image."
                    or {**existing[name], "description": row["description"]} != row):
                raise ValueError("Review existing product " + name)
            existing[name]["description"] = row["description"]
            updated = True
        if name not in existing:
            current["data"].append(row)
        for key in row["supported_endpoint_types"]:
            endpoint = source["supported_endpoint"][key]
            if current["supported_endpoint"].setdefault(key, endpoint) != endpoint:
                raise ValueError("Existing endpoint differs: " + key)
    if updated or any(row["model_name"] not in existing for row in rows):
        current["pricing_version"] = hashlib.sha256(r.encode(current["data"]).encode()).hexdigest()[:32]
    changed[r.CATALOG] = r.encode(current)
    sort = "model_square_setting.sort_models"
    order = json.loads(opts[sort])
    changed[sort] = r.encode(order + [row["model_name"] for row in rows if row["model_name"] not in order])
    for lang, copy in translations.items():
        key = "IAPICatalogLocale_" + lang
        data = json.loads(opts[key])
        for name in r.TRIPO_MODELS:
            data["descriptions"][name] = copy["descriptions"][name]
        changed[key] = r.encode(data)
    changed = {k: v for k, v in changed.items() if opts.get(k) != v}
    if any(len(v.encode()) > 65535 for v in changed.values()):
        raise ValueError("Excessive option size")
    catalog = {**current, "data": rows}
    routes = {name: ("leo", r.LEO, 61, None) for name in r.TRIPO_MODELS}
    specs = r.channel_specs(catalog, routes)
    channels = si.all("/api/channel/")
    if not any(c["name"] == "leo / si-video" and c["base_url"] == r.LEO and c["status"] == 1
               and c.get("remark") == "reimport-si:v5" for c in channels):
        raise ValueError("Expected the active Leo v5 source")
    existing = {}
    for channel in channels:
        if channel["name"] in specs:
            if (channel["name"] in existing or channel["status"] != 1 or
                    any(channel.get(k) != v for k, v in specs[channel["name"]].items())):
                raise ValueError("Review the existing Tripo channel")
            existing[channel["name"]] = channel
        elif set(channel["models"].split(",")) & r.TRIPO_MODELS:
            raise ValueError("Existing route collision")
    prices = r.price_updates(catalog, routes, si.call("GET", "/api/option/model_pricing"))
    return {"catalog": catalog, "options": changed, "routes": routes, "channels": specs,
            "before": {k: opts[k] for k in changed}, "prices": prices, "existing": existing}
