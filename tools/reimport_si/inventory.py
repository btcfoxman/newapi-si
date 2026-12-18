"""Read the four 3.5 pre services over loopback and export only model capabilities.

Run via SSH stdin, e.g. ssh pre35 python3 - < inventory.py > inventory.json.
No files are written on the host. No task, generation or account endpoint is used.
"""
import json
import subprocess
import tomllib
import urllib.request


def get(port, path, key):
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                     headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(request, timeout=12) as response:
        return json.load(response)


def contract(product):
    public = {field: product[field] for field in (
        "model", "family", "enabled", "kind", "version", "default_resolution")}
    public["resolutions"] = {
        resolution: {key: variant["rule"].get(key)
                     for key in ("mode", "reference_mode", "max_seconds", "max_reference_seconds")}
        for resolution, variant in product["resolutions"].items()
    }
    return public


def main():
    sources = {}
    for name, port in [("leo", 8792), ("lingya", 8787), ("imgs", 8790), ("flow", None)]:
        container = json.loads(subprocess.check_output(["docker", "inspect", name + "2api"]))[0]
        env = dict(pair.split("=", 1) for pair in container["Config"]["Env"])
        if name in ("leo", "lingya"):
            catalog = get(port, "/internal/billing/catalog", env[name.upper() + "_COST_SYNC_TOKEN"])
            sources[name] = [contract(p) for p in catalog["products"]]
            settings = get(port, "/api/settings", env[name.upper() + "_ADMIN_TOKEN"])
            if name == "leo":
                models = get(port, "/v1/models", env["LEO_API_KEY"])
                sources["leo_models"] = [item["id"] for item in models["data"]]
                ready = settings.get("libapi_channel_enabled") and settings.get("libapi_api_key")
                mapping = settings.get("libapi_model_map")
            else:
                ready = settings.get("enable_libapi_fallback") and settings.get("libapi_api_key_configured")
                mapping = settings.get("libapi_fallback_model_map")
            sources[name + "_routes"] = [k for k, v in json.loads(mapping or "{}").items() if ready and v]
            if name == "leo":
                for provider in ("sdhapi", "sdmapi"):
                    if not settings.get(provider+"_channel_enabled"):
                        continue
                    routes=json.loads(settings.get(provider+"_model_map") or "{}")
                    sources[name+"_routes"].extend(k for k,v in routes.items() if k=="muse-video-2" and v)
                sources[name+"_routes"]=sorted(set(sources[name+"_routes"]))
            if name == "lingya":
                # SD 2.6 launches on CLIAPI before LIBAPI is enabled. Discover
                # configured live CLI/IJM routes without enabling a provider.
                for provider, credential in [("cliapi", "cliapi_helper_token_configured"), ("ijmapi", "ijmapi_api_key_configured")]:
                    if not settings.get("enable_" + provider + "_fallback") or not settings.get(credential):
                        continue
                    routes = json.loads(settings.get(provider + "_fallback_model_map") or "{}")
                    sources[name + "_routes"].extend(k for k, v in routes.items() if k.startswith("sd-2-6") and v)
                sources[name + "_routes"] = sorted(set(sources[name + "_routes"]))
        elif name == "imgs":
            sources[name] = get(port, "/api/image-rules", env["IMGS_ADMIN_TOKEN"])["models"]
            settings = get(port, "/api/settings", env["IMGS_ADMIN_TOKEN"])
            routes = json.loads(settings.get("image_model_routes_json") or "{}")
            # Imgs2API has native fallback routes outside its explicit overrides.
            if env.get("IMGS_FLOWAPI_API_KEY") and "*" not in routes:
                for model in ("nano-banana-2-lite", "nano-banana-2.1", "nano-banana-3"):
                    routes.setdefault(model, "flowapi")
            if env.get("IMGS_MUSAPI_API_KEY"):
                routes.setdefault("muse-image", "musapi")
            sources["image_routes"] = list(routes)
        elif name == "flow":
            config = next(m["Source"] for m in container["Mounts"]
                          if m["Destination"] == "/app/config/setting.toml")
            with open(config, "rb") as file:
                key = tomllib.load(file)["global"]["api_key"]
            models = get(int(env["FLOW2API_HOST_PORT"]), "/v1/models", key)
            sources[name] = [item["id"] for item in models["data"]]
    print(json.dumps(sources))


if __name__ == "__main__":
    main()
