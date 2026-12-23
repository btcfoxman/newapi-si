"""Adapt ByAiden's community Tripo v1.2.2 to our Canvas generation operations.

The marketplace file is fetched by digest. Preserve the native task codec,
artifact proxy and author attribution. A different release requires review.
"""
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

DIGEST = "72a6c28e84649dd701e35d6468bf47cda4139fc728ed0ec78d727bbb8448114d"
MODELS = ["sd3d-3.0", "tripo-p2", "tripo-v3.1", "hyper-rodin-2.5"]
KEY = "byaiden_tripo"


def adapt(raw):
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Community Tripo digest mismatch")
    source = raw.decode()
    start = source.index("export const meta = ") + len("export const meta = ")
    end = source.index(";\n", start)
    meta = json.loads(source[start:end])
    assert meta["key"] == KEY and meta["version"] == "1.2.2"
    meta.update(version="1.2.2+canvas.3", models=MODELS, baseUrl="https://leo2api.overseasapi.com",
                description={"en": "Generate GLB from text or images, including up to six views for Seed3D", "zh": "文字或图片生成 GLB 模型，Seed3D 支持最多六个视角"})
    meta.pop("usageExamples", None)
    meta["usageSchema"] = {"requests": {"type": "number", "unit": "count",
        "description": {"en": "One 3D generation", "zh": "一次三维生成"}}}
    meta["routes"] = [meta["routes"][0], meta["routes"][1], meta["routes"][2], meta["routes"][-1]]
    meta["routes"][0]["models"] = MODELS[1:]
    meta["routes"][1]["models"] = MODELS
    meta["routes"][2]["models"] = [MODELS[0]]
    source = source[:start] + json.dumps(meta, ensure_ascii=False, indent=2) + source[end:]
    source = source.replace("const GENERATION_MODELS = H_MODELS.concat(P_MODELS);",
                            "const GENERATION_MODELS = " + json.dumps(MODELS) + ";")
    # No native Tripo credits or processing options apply to these fixed-price SKUs.
    start = source.index("function tripoRequest(")
    end = source.index("function storedRequest(", start)
    source = source[:start] + """function tripoRequest(source, type, model) {
  if (!plainObject(source) || !GENERATION_MODELS.includes(model) || source.model !== model)
    throw new Error("invalid 3D model or input");
  const inputKey = {text_to_model:"prompt", image_to_model:"input", multiview_to_model:"inputs"}[type];
  if (!inputKey) throw new Error("unsupported 3D operation");
  const options = {geometry_quality:["low","standard","detailed"], texture:[false,true],
                   texture_quality:["standard","detailed"], smoothness:["smooth","micro"]};
  const result = {type, model};
  for (const key of Object.keys(source)) {
    if (key === "model" || key === inputKey) continue;
    if (!Object.prototype.hasOwnProperty.call(options, key) || !options[key].includes(source[key]))
      throw new Error("invalid 3D generation option");
    result[key] = source[key];
  }
  const slots = ["front", "back", "left", "right", "top", "bottom"];
  function viewURL(value, slot) {
    if (typeof value !== "string" || value.length > 8192 || value.trim() !== value ||
        !/^https?:[/][/][^/?#@]+([/?#]|$)/i.test(value) || /[\\s\\x00-\\x1f]/.test(value))
      throw new Error("invalid view URL");
    return imageURL(value, slot);
  }
  if (type === "multiview_to_model") {
    const entries = source.inputs;
    if (model !== "sd3d-3.0" || !Array.isArray(entries) || entries.length < 2 || entries.length > 6)
      throw new Error("invalid Seed3D views");
    const positional = entries.length === 4 && entries.every(v => !plainObject(v));
    const positions = ["front","left","back","right"];
    const seen = new Set();
    const inputs = [];
    entries.forEach((item, index) => {
      if (positional && (item === null || item === "")) return;
      if (!positional && (!plainObject(item) || Object.keys(item).length !== 1))
        throw new Error("each view requires one name");
      const slot = positional ? positions[index] : Object.keys(item)[0];
      if (!slots.includes(slot) || seen.has(slot)) throw new Error("unknown or duplicate view");
      seen.add(slot);
      inputs.push({[slot]:viewURL(positional ? item : item[slot], slot)});
    });
    if (!seen.has("front") || inputs.length < 2) throw new Error("front and one other view required");
    return Object.assign(result, {inputs});
  }
  if (type === "text_to_model" && model !== "sd3d-3.0" && typeof source.prompt === "string") {
    const prompt = source.prompt.trim();
    if (!prompt || Array.from(prompt).length > 1024 || prompt.includes("\\0")) throw new Error("invalid prompt");
    return Object.assign(result, {prompt});
  }
  if (type === "image_to_model") {
    const obj = plainObject(source.input);
    if (model === "sd3d-3.0" && obj && !Object.prototype.hasOwnProperty.call(obj, "url")) {
      if (!Object.prototype.hasOwnProperty.call(obj, "front")) throw new Error("front is required");
      const input = {};
      for (const slot of Object.keys(obj)) {
        const value = obj[slot];
        if (!slots.includes(slot)) throw new Error("invalid image view");
        input[slot] = viewURL(value, slot);
      }
      return Object.assign(result, {input});
    }
    return Object.assign(result, {input: viewURL(imageURL(source.input, "input"), "input")});
  }
  throw new Error("unsupported 3D operation");
}

""" + source[end:]
    start = source.index("export function extractUsage(ctx)")
    end = source.index("export function buildQueryRequest", start)
    source = source[:start] + "export function extractUsage(ctx) { return ctx.usagePurpose === \"billing_ratios\" ? null : {requests: 1}; }\n\n" + source[end:]
    start = source.index("export function extractUsageOnComplete(")
    end = source.index("export function listArtifacts", start)
    source = source[:start] + """export function extractUsageOnComplete(task, result, body) {
  if (result.status !== "SUCCESS") return null;
  const data = taskObject(body);
  if (!data || data.task_id !== task.taskId || data.status !== "success") throw new Error("Invalid 3D receipt");
  return {requests: 1};
}

""" + source[end:]
    return source.encode()


if __name__ == "__main__":
    if len(sys.argv) == 2:
        raw = Path(sys.argv[1]).read_bytes()
    else:
        with urllib.request.urlopen("https://raw.githubusercontent.com/ByAiden/newapi-tripo-plugin/e9514d8426fe3cdbffe621d9bea5078da518fae7/plugin.js", timeout=30) as response:
            raw = response.read()
    Path(__file__).with_name("tripo.community.js").write_bytes(raw)
    result = adapt(raw)
    Path(__file__).with_name("tripo.js").write_bytes(result)
    print(hashlib.sha256(result).hexdigest())
