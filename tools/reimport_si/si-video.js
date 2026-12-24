// Fixed public presets. Each model has one resolution and one per-second rate.
// Values are minimum duration, maximum duration, resolution and reference limit.
const presets = {
  "muse-video-2": [5, 30, "720p", 30],
  "sd-2-6": [4, 30, "720p", 30],
  "sd-2-6-1080p": [4, 30, "1080p", 30],
  "sd-2-6-4k": [4, 30, "4k", 30],
  "sd-2-6-flash-480p": [4, 30, "480p", 30],
  "sd-2-6-flash": [4, 30, "720p", 30],
  "sd-2-6-flash-1080p": [4, 30, "1080p", 30],

  "sd-2-0": [4, 15, "720p", 15],
  "sd-2-0-480p": [4, 15, "480p", 15],
  "sd-2-0-1080p": [4, 15, "1080p", 15],
  "sd-2-0-4k": [4, 15, "4k", 15],
  "sd-2-0-mini": [4, 15, "720p", 15],
  "sd-2-0-mini-480p": [4, 15, "480p", 15],
  "sd-2-0-fast": [4, 15, "720p", 15],
  "sd-2-0-fast-480p": [4, 15, "480p", 15],
  "sd-2-5": [4, 30, "720p", 30],
  "sd-2-5-480p": [4, 30, "480p", 30],
  "sd-2-5-1080p": [4, 30, "1080p", 30],
  "sd-2-5-4k": [4, 30, "4k", 30],
  "sd-2-5-flash": [4, 30, "720p", 30],
  "sd-2-5-flash-480p": [4, 30, "480p", 30],
  "omni-flash-1.2": [4, 15, "720p"],
  "minimax-h3": [5, 15, "1440p"],
  "minimax-h3-768p": [5, 15, "768p"],
  "happyhorse-1.0": [5, 15, "720p"],
  "happyhorse-1.1-1080p": [4, 15, "1080p"],
  "vidu-q4-540p": [3, 16, "540p"],
  "kling-4.0": [4, 30, "720p", 30],
  "kling-4.0-1080p": [4, 30, "1080p", 30],
  "happywan": [4, 45, "720p", 45],
  "happywan-480p": [4, 45, "480p", 45],
  "happywan-1080p": [4, 45, "1080p", 45],
  "wan-3.0-480p": [2, 30, "480p"],
  "wan-3.0-1080p": [2, 30, "1080p"],
  "wan-3.0-prime-1080p": [4, 15, "1080p"],
  "magi-2-1080p": [4, 30, "1080p", 30],
};

export const meta = {
  apiVersion: 1, key: "si-video", version: "1.0.3", author: {name: "IAPI"},
  name: "IAPI Video",
  description: {en: "Video generation with fixed resolution presets", zh: "按预设分辨率生成视频"},
  models: Object.keys(presets), protocols: ["openai_video"], fetchMode: "per_task",
  usageSchema: {
    seconds: {type: "number", unit: "second", description: {en: "Video generation unit price", zh: "视频生成单价"}},
    input_video_seconds: {type: "number", unit: "second", description: {en: "Reference video unit price", zh: "参考视频单价"}},
  },
};

function mediaURL(value) {
  if (typeof value !== "string" || !/^https?:\/\/[^\s/?#@]+(?:[/?][^\s]*)?$/.test(value)) {
    throw new Error("Expected an HTTP or HTTPS media URL");
  }
  return value;
}

function payload(model, raw) {
  const preset = presets[model];
  if (!Array.isArray(preset) || !raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new Error("Unsupported video request");
  }
  const body = {model, duration: 5, resolution: preset[2]};
  const muse = model === "muse-video-2";
  for (const source of [raw.metadata, raw]) {
    if (source === undefined) continue;
    if (!source || typeof source !== "object" || Array.isArray(source)) throw new Error("Invalid metadata");
    if (source.n !== undefined && source.n !== 1 && source.n !== "1") throw new Error("Only one output is supported");
    if (muse && source.quantity !== undefined && source.quantity !== 1 && source.quantity !== "1") throw new Error("Only one output is supported");
    for (const seconds of [source.seconds, source.duration]) {
      if (seconds === undefined) continue;
      if (!(Number.isInteger(seconds) || (typeof seconds === "string" && /^[1-9][0-9]?$/.test(seconds))) ||
          Number(seconds) < preset[0] || Number(seconds) > preset[1]) throw new Error("Invalid video duration");
      if (body.seconds !== undefined && body.seconds !== Number(seconds)) throw new Error("Conflicting video durations");
      body.duration = body.seconds = Number(seconds);
    }
    if (source.resolution !== undefined && String(source.resolution).toLowerCase() !== preset[2]) {
      throw new Error("Resolution does not match model");
    }
    for (const key of ["prompt", "aspect_ratio", "negative_prompt"]) {
      if (source[key] === undefined) continue;
      if (typeof source[key] !== "string") throw new Error("Invalid " + key);
      body[key] = source[key];
    }
    for (const key of ["watermark", "generate_audio"]) {
      if (source[key] === undefined) continue;
      if (typeof source[key] !== "boolean") throw new Error("Invalid " + key);
      body[key] = source[key];
    }
    for (const kind of ["image", "video", "audio"]) {
      const key = kind + "_urls";
      for (const field of [key, kind + "_url", "reference_" + kind + "s", kind + "s", kind === "image" ? "input_reference" : "input_" + kind]) {
        const value = source[field];
        if (value === undefined) continue;
        const urls = Array.isArray(value) ? value : [value];
        body[key] = (body[key] || []).concat(urls.map(mediaURL));
        const limit = muse ? (kind === "image" ? 20 : 5) : model.startsWith("sd-2-6") ? (model.includes("flash") ? (kind === "image" ? 10 : 5) : (kind === "image" ? 30 : 10)) : (kind === "image" ? 50 : 10);
        if (body[key].length > limit) throw new Error("Too many references");
      }
    }
    if (model.startsWith("sd-2-6") && source.mode !== undefined) {
      if (!["t2v", "i2v", "i2v_first_last", "reference_material", "reference_images", "m2v"].includes(source.mode)) throw new Error("Unsupported Seedance 2.6 mode");
      body.mode = source.mode;
    }
    if (muse && source.mode !== undefined) {
      if (!["t2v", "reference_material", "reference_images", "generate", "m2v"].includes(source.mode)) throw new Error("Unsupported Muse Video 2 mode");
      body.mode = source.mode;
    }
    for (const frame of ["first_frame", "last_frame"]) {
      const url = source[frame + "_url"] || source[frame];
      if (muse && url) throw new Error("Muse Video 2 does not support first or last frames");
      if (url) body[frame + "_url"] = mediaURL(url);
    }
  }
  if (muse) {
    if ((body.prompt || "").length > 32000) throw new Error("Prompt exceeds 32000 characters");
    if (body.aspect_ratio && !["16:9", "9:16", "4:3", "3:4", "1:1", "21:9"].includes(body.aspect_ratio)) throw new Error("Unsupported Muse Video 2 aspect ratio");
    if (body.mode === "t2v" && ["image", "video", "audio"].some(kind => (body[kind + "_urls"] || []).length)) throw new Error("Text-to-video does not accept references");
  }
  delete body.seconds;
  return body;
}

function output(data) {
  return data.video_url || (data.result_urls && data.result_urls[0]) ||
    (data.data && data.data[0] && data.data[0].url);
}

export const protocols = {
  openai_video: {
    decodeRequest(ctx) {
      if (ctx.body.kind !== "json") throw new Error("Send JSON with media URLs");
      return {kind: "submit", model: ctx.model, action: "generate", requestBody: payload(ctx.model, ctx.body.value)};
    },
    render(ctx, task) {
      const statuses = {NOT_START: "queued", SUBMITTED: "queued", QUEUED: "queued", IN_PROGRESS: "in_progress", SUCCESS: "completed", FAILURE: "failed"};
      const result = {id: task.task_id, object: "video", status: statuses[task.status] || "unknown",
        model: (task.properties || {}).origin_model_name, created_at: task.created_at,
        progress: Number(String(task.progress || "0").replace("%", ""))};
      if (task.status === "SUCCESS") result.video_url = mediaURL(output(task.data));
      if (task.status === "FAILURE") result.error = {message: "Video generation failed"};
      return result;
    },
  },
};

function path(model) {
  return model.startsWith("sd-") ? "/api/videos" : "/v1/videos";
}

export function buildSubmitRequest(ctx) {
  const body = payload(ctx.model, ctx.requestBody);
  return {method: "POST", url: ctx.baseUrl + path(ctx.model) + (ctx.model.startsWith("sd-") ? "/generate" : ""),
    headers: {Authorization: "Bearer " + ctx.apiKey, "Content-Type": "application/json"}, body};
}

function reservation(ctx) {
  const body = payload(ctx.model, ctx.requestBody);
  const references = (body.video_urls || []).length;
  return {seconds: body.duration, references, input_video_seconds: references ? presets[ctx.model][3] || 0 : 0};
}

export function extractUsage(ctx) {
  if (ctx.usagePurpose === "billing_ratios") return null;
  const usage = reservation(ctx);
  return {seconds: usage.seconds, input_video_seconds: usage.input_video_seconds};
}

export function parseSubmitResponse(ctx, response) {
  const id = response.body && response.body.id;
  if (typeof id !== "string" || !/^[a-zA-Z0-9_-]{1,160}$/.test(id)) throw new Error("Invalid upstream video ID");
  return {taskId: id, taskData: {status: "queued"}, state: reservation(ctx)};
}

export function buildQueryRequest(ctx) {
  return {method: "GET", url: ctx.baseUrl + path(ctx.model) + "/" + encodeURIComponent(ctx.taskId),
    headers: {Authorization: "Bearer " + ctx.apiKey}};
}

// Only the final authenticated response can reduce the reference reservation.
function measuredReference(state, body) {
  const limit = state.input_video_seconds;
  if (!limit) return 0;
  const receipt = body.billing_usage;
  if (receipt) {
    const seconds = receipt.input_video_seconds;
    if (receipt.version === 1 && ["verified", "upstream"].includes(receipt.input_video_seconds_source) &&
        Number.isFinite(seconds) && seconds > 0 && seconds <= limit) return seconds;
    throw new Error("Invalid video receipt");
  }
  const inputs = (body.media_metadata || {}).inputs;
  if (!Array.isArray(inputs)) throw new Error("Missing video measurements");
  const videos = inputs.filter(item => item.kind === "video");
  if (videos.length !== state.references) throw new Error("Incomplete video measurements");
  let total = 0;
  for (const video of videos) {
    if (video.trusted !== true || video.source !== "ffprobe" || !/^[a-f0-9]{64}$/i.test(video.sha256) ||
        !Number.isFinite(video.duration_seconds) || video.duration_seconds <= 0) throw new Error("Invalid video measurement");
    total += video.duration_seconds;
  }
  if (total > limit) throw new Error("Reference duration exceeds the model limit");
  return total;
}

export function extractUsageOnComplete(ctx, result, body) {
  if (result.status !== "SUCCESS") return null;
  if (body.id !== ctx.taskId || !["succeeded", "completed"].includes(body.status)) throw new Error("Invalid task receipt");
  const seconds = ctx.state.seconds;
  if (!Number.isInteger(seconds) || seconds < presets[ctx.model][0] || seconds > presets[ctx.model][1]) throw new Error("Invalid task duration");
  return {seconds, input_video_seconds: measuredReference(ctx.state, body)};
}

export function parseTaskResult(ctx, body) {
  if (!body || body.id !== ctx.taskId) throw new Error("Unexpected video task");
  if (["failed", "timeout", "canceled", "cancelled", "expired"].includes(body.status)) {
    return {status: "FAILURE", reason: "Video generation failed"};
  }
  if (["completed", "succeeded"].includes(body.status)) {
    const result = {status: "SUCCESS", progress: "100%"};
    try {
      result.url = mediaURL(output(body));
      extractUsageOnComplete(ctx, result, body);
    } catch (error) {
      return {status: "FAILURE", reason: "Video result or usage could not be verified"};
    }
    return result;
  }
  return {status: body.status === "queued" ? "QUEUED" : "IN_PROGRESS",
    progress: Math.max(0, Math.min(99, parseInt(body.progress, 10) || 0)) + "%"};
}

export function listArtifacts(task) {
  return task.status === "SUCCESS" && output(task.data) ? [{key: "video", type: "video"}] : [];
}

export function buildContentRequest(ctx) {
  if (ctx.artifactKey !== "video") throw new Error("artifact_not_found");
  return {method: ctx.clientRequest.method, url: mediaURL(output(ctx.data)), credentialless: true};
}
