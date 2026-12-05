// reimport-si replaces only this catalog literal. No credentials belong here.
const PRODUCTS = {}; // @leo-products
const VERSION = "1.0.0"; // @leo-version
const invalid = "请求参数未通过上游校验，请检查参数或参考素材后重试~";
const failed = "生成失败，请稍后重试~";
const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
const number = (value, min, max) => {
  if (typeof value !== "number" || !Number.isFinite(value) || value < min || value > max) throw new Error(invalid);
  return value;
};
const field = (unit, en, zh) => ({type: "number", unit, description: {en, zh}});
const resolutionSchema = product => {
  const resolutions = product.usage_resolutions || Object.keys(product.resolutions), labels = {};
  for (const value of resolutions) labels[value] = own(product.resolutions, value) ? {en:value, zh:value} : {en:value + " (historical tasks only)", zh:value + "（仅历史任务）"};
  return {enum:resolutions, enumLabels:labels, description:{en:"Output resolution", zh:"输出分辨率"}};
};
const schema = product => product.kind === "image" ? {
  image_count: field("count", "Image generation unit price", "图片生成单价"),
  requests: field("count", "Successful task unit price", "成功任务单价"), resolution: resolutionSchema(product),
} : {
  seconds: field("second", "Video generation unit price", "视频生成单价"),
  input_video_seconds: field("second", "Reference video unit price", "参考视频单价"),
  requests: field("count", "Successful task unit price", "成功任务单价"), resolution: resolutionSchema(product),
};
const models = Object.keys(PRODUCTS);
export const meta = {
  apiVersion: 1, key: "leo-task", name: "Leo", version: VERSION,
  description: {en: "Direct Leo generation with verified usage settlement", zh: "直连 Leo，按可信用量结算"},
  author: {name: "btcfoxman"}, models, fetchMode: "per_task", upstreams: ["vendor"],
  usageProfiles: models.map(model => ({models: [model], schema: schema(PRODUCTS[model])})),
  protocols: [
    {name: "openai_responses", supports: ["stream", "sync", "background"]},
    ...(models.some(m => PRODUCTS[m].kind === "video") ? [{name: "openai_video", models: models.filter(m => PRODUCTSKind(m, "video"))}] : []),
    ...(models.some(m => PRODUCTS[m].kind === "image") ? [{name: "openai_image", models: models.filter(m => PRODUCTSKind(m, "image"))}] : []),
  ],
};
function PRODUCTSKind(model, kind) { return PRODUCTS[model].kind === kind; }

function values(ctx) {
  const body = Object.assign({}, ctx.requestBody || {});
  const model = ctx.upstreamModel || ctx.model || body.model;
  const product = PRODUCTS[model];
  if (!product) throw new Error(invalid);
  const resolution = String(body.resolution || product.default_resolution).toLowerCase();
  const variant = product.resolutions[resolution];
  if (!variant) throw new Error(invalid);
  const rule = variant.rule;
  body.model = model; body.resolution = resolution; body.billing_rule_version = product.version;
  // These aliases are normalized before both reservation and upstream submit.
  const references = [];
  for (const key of ["video_url", "video_urls", "videos", "reference_video", "reference_videos"]) {
    const source = body[key];
    if (source !== undefined && source !== null && source !== "") references.push(...(Array.isArray(source) ? source : [source]));
  }
  if (references.length) body.video_urls = references;
  let declared;
  if (own(body, "input_video_seconds")) declared = number(body.input_video_seconds, 0, rule.reference_mode === "off" ? 3600 : Number(rule.reference_max_seconds));
  const reference = references.length && rule.reference_mode !== "off" ? (declared === undefined ? Number(rule.reference_max_seconds) : declared) : 0;
  const seconds = product.kind === "video" ? number(Number(body.duration ?? body.seconds ?? rule.default_seconds), Number(rule.min_seconds), Number(rule.max_seconds)) : 0;
  const count = number(Number(body.n ?? body.quantity ?? rule.expected_count), 1, Number(rule.max_count));
  if (!Number.isInteger(count)) throw new Error(invalid);
  if (product.kind === "video") body.duration = seconds;
  else body.n = count;
  return {body, product, rule, facts: product.kind === "video" ? {seconds, input_video_seconds: reference, requests: 1, resolution} : {image_count: count, requests: 1, resolution}};
}

export function buildSubmitRequest(ctx) {
  const normalized = values(ctx);
  return {url: ctx.baseUrl + "/v1/generations", method: "POST", headers: {Authorization: "Bearer " + ctx.apiKey, "Content-Type": "application/json"}, body: normalized.body};
}
export function extractUsage(ctx) { return ctx.usagePurpose === "billing_ratios" ? null : values(ctx).facts; }
export function parseSubmitResponse(ctx, resp) {
  const body = resp.body || {}, normalized = values(ctx);
  if (!body.id || resp.status >= 400) throw new Error(failed);
  return {taskId: body.id, taskData: body, state: {contract: {version: normalized.product.version, model: normalized.body.model,
    resolution: normalized.body.resolution, kind: normalized.product.kind, rule: normalized.rule}, missingUsage: 0}};
}
export function buildQueryRequest(ctx) {
  return {url: ctx.baseUrl + "/v1/generations/" + encodeURIComponent(ctx.taskId), method: "GET", headers: {Authorization: "Bearer " + ctx.apiKey}};
}
function receipt(ctx, body) {
  const state = ctx.state || {}, contract = state.contract, usage = body && body.billing_usage;
  if (!contract || !usage || usage.version !== 1 || usage.rule_version !== contract.version || usage.model !== contract.model || usage.resolution !== contract.resolution) throw new Error(failed);
  const facts = {resolution: usage.resolution, requests: number(usage.requests, 1, 1)};
  if (contract.kind === "video") {
    facts.seconds = number(usage.seconds, Number(contract.rule.min_seconds), Number(contract.rule.max_seconds));
    facts.input_video_seconds = number(usage.input_video_seconds, 0, Number(contract.rule.reference_max_seconds));
    if (!["none", "leo_probe", "upstream"].includes(usage.input_video_seconds_source)) throw new Error(failed);
    if (usage.input_video_seconds_source === "none" && usage.input_video_seconds !== 0) throw new Error(failed);
  } else {
    facts.image_count = number(usage.image_count, 1, 128);
    if (!Number.isInteger(facts.image_count)) throw new Error(failed);
  }
  return facts;
}
export function parseTaskResult(ctx, body) {
  if (body.id !== ctx.taskId) return {status: "UNKNOWN"};
  const statuses = {queued: "QUEUED", pending: "QUEUED", processing: "IN_PROGRESS", running: "IN_PROGRESS", generating: "IN_PROGRESS", submitting: "IN_PROGRESS", succeeded: "SUCCESS", failed: "FAILURE"};
  const status = statuses[body.status];
  if (!status) return {status: "UNKNOWN"};
  if (status === "SUCCESS") {
    try { receipt(ctx, body); }
    catch (_error) {
      const state = Object.assign({}, ctx.state, {missingUsage: Number((ctx.state || {}).missingUsage || 0) + 1});
      return {status: state.missingUsage >= 3 ? "FAILURE" : "IN_PROGRESS", reason: failed, state};
    }
  }
  return {status, progress: Math.min(100, Math.max(0, Number(body.progress || 0))) + "%", ...(status === "FAILURE" ? {reason: failed} : {})};
}
export function extractUsageOnComplete(ctx, _result, body) { return receipt(ctx, body); }
function items(task) { return Array.isArray((task.data || {}).data) ? task.data.data : []; }
export function listArtifacts(task) {
  if (task.status !== "SUCCESS") return [];
  const kind = ((task.data || {}).billing_usage || {}).image_count > 0 ? "image" : "video";
  return items(task).filter(item => item.url).map((_item, i) => ({key: "result-" + i, type: kind}));
}
export function buildContentRequest(ctx) {
  const match = /^result-(\d+)$/.exec(ctx.artifactKey || "");
  const item = match && items(ctx)[Number(match[1])];
  if (!item || !/^https?:\/\//.test(item.url || "")) throw new Error("artifact_not_found");
  return {url: item.url, method: ctx.clientRequest.method, headers: {}};
}
function decode(ctx) {
  if (!ctx.body || ctx.body.kind !== "json" || !ctx.body.value || Array.isArray(ctx.body.value)) throw new Error(invalid);
  const body = Object.assign({}, ctx.body.value);
  for (const key of ["seconds", "duration", "resolution", "input_video_seconds", "n", "aspect_ratio", "video_urls", "image_urls"]) {
    if (body[key] === undefined && body.metadata && body.metadata[key] !== undefined) body[key] = body.metadata[key];
  }
  body.model = ctx.model || body.model;
  if (typeof body.input === "string") body.prompt = body.input;
  else if (Array.isArray(body.input)) {
    const texts = [], images = [], videos = [];
    for (const message of body.input) {
      if (!message || typeof message !== "object") continue;
      for (const part of (Array.isArray(message.content) ? message.content : [message])) {
        if (!part || typeof part !== "object") continue;
        if (["text", "input_text"].includes(part.type)) texts.push(part.text || "");
        if (["input_image", "image_url"].includes(part.type)) images.push(typeof part.image_url === "object" ? part.image_url.url : part.image_url);
        if (["input_video", "video_url"].includes(part.type)) videos.push(typeof part.video_url === "object" ? part.video_url.url : part.video_url);
      }
    }
    body.prompt = texts.join("\n"); if (images.length) body.image_urls = images; if (videos.length) body.video_urls = videos;
  }
  if (!String(body.prompt || "").trim()) throw new Error(invalid);
  return {kind: "submit", model: body.model, action: "generate", requestBody: body};
}
function videoRender(ctx, task) {
  const body = task.data || {};
  return {id: task.task_id, object: "video", model: ctx.model, status: task.status === "SUCCESS" ? "completed" : task.status === "FAILURE" ? "failed" : "in_progress",
    created_at: task.created_at, data: items(task), billing_usage: body.billing_usage, ...(task.status === "FAILURE" ? {error: {code: "generation_failed", message: failed}} : {})};
}
function finalResponse(ctx, task) {
  const content = items(task).map(item => item.url).filter(Boolean).join("\n");
  return {output: [{type: "message", role: "assistant", content: [{type: "output_text", text: content}]}]};
}
export const protocols = {
  openai_responses: {decodeRequest: decode, renderFinal: finalResponse, renderEvents: (ctx, task, previous) => {
    const done = ["SUCCESS", "FAILURE"].includes(task.status), state = {status: task.status};
    if (previous?.status === task.status) return {events: [], state, done};
    const events = task.status === "SUCCESS" ? [{type: "output", data: items(task).map(i => i.url).join("\n")}] : task.status === "FAILURE" ? [{type: "error", code: "generation_failed", message: failed}] : [{type: "progress", message: "processing"}];
    return {events, state, done};
  }},
};
if (models.some(m => PRODUCTSKind(m, "video"))) protocols.openai_video = {decodeRequest: decode, render: videoRender};
if (models.some(m => PRODUCTSKind(m, "image"))) protocols.openai_image = {decodeRequest: decode, render: (_ctx, task) => ({data: items(task).map(item => ({url: item.url})), billing_usage: (task.data || {}).billing_usage})};
