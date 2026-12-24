const specs = {"sd-2-0":{"provider":"lingya","minimum":4,"maximum":15,"reference":15,"default":"720p","tiers":["720p","480p","1080p","4k"]},"sd-2-0-mini":{"provider":"lingya","minimum":4,"maximum":15,"reference":15,"default":"720p","tiers":["720p","480p"]},"sd-2-0-fast":{"provider":"lingya","minimum":4,"maximum":15,"reference":15,"default":"720p","tiers":["720p","480p"]},"sd-2-5":{"provider":"lingya","minimum":4,"maximum":30,"reference":30,"default":"720p","tiers":["720p","480p","1080p","4k"]},"sd-2-5-flash":{"provider":"lingya","minimum":4,"maximum":30,"reference":30,"default":"720p","tiers":["720p","480p"]},"omni-flash-1.2":{"provider":"flow","minimum":4,"maximum":15,"reference":0,"default":"720p","tiers":["720p"]},"minimax-h3":{"provider":"leo","minimum":5,"maximum":15,"reference":0,"default":"2k","tiers":["2k","768p"]},"happyhorse-1.0":{"provider":"leo","minimum":5,"maximum":15,"reference":0,"default":"720p","tiers":["720p"]},"happyhorse-1.1":{"provider":"leo","minimum":4,"maximum":15,"reference":0,"default":"720p","tiers":["720p","1080p"]},"vidu-q4":{"provider":"leo","minimum":3,"maximum":16,"reference":0,"default":"720p","tiers":["720p","540p"]},"kling-4.0":{"provider":"leo","minimum":4,"maximum":30,"reference":30,"default":"720p","tiers":["720p","1080p"]},"happywan":{"provider":"leo","minimum":4,"maximum":45,"reference":45,"default":"720p","tiers":["720p","480p","1080p"]},"wan-3.0":{"provider":"leo","minimum":2,"maximum":30,"reference":0,"default":"720p","tiers":["720p","480p","1080p"]},"wan-3.0-prime":{"provider":"leo","minimum":4,"maximum":15,"reference":0,"default":"720p","tiers":["720p","1080p"]},"magi-2":{"provider":"leo","minimum":4,"maximum":30,"reference":30,"default":"1080p","tiers":["1080p"]},"hailuo-2.3":{"provider":"leo","minimum":6,"maximum":10,"reference":0,"default":"768p","tiers":["768p"]},"muse-video":{"provider":"leo","minimum":5,"maximum":10,"reference":0,"default":"720p","tiers":["720p"]},"pixverse-v7":{"provider":"leo","minimum":4,"maximum":60,"reference":30,"default":"720p","tiers":["720p","480p","1080p","2k"]},"kling-pre-4.5":{"provider":"leo","minimum":4,"maximum":45,"reference":0,"default":"480p","tiers":["480p","1080p"]},"sd-2-6-flash":{"provider":"lingya","minimum":4,"maximum":30,"reference":30,"default":"720p","tiers":["720p","480p","1080p"]},"sd-2-6-flash-480p":{"provider":"lingya","minimum":4,"maximum":30,"reference":30,"default":"480p","tiers":["480p"]}};
const TIERS = ["1080p","2k","480p","4k","540p","720p","768p"];
const languages = ["en","zh","zh-TW","fr","ja","ru","vi"];
const phrases = {
  failed: ["Generation failed. Please try again.", "生成失败，请重试。","生成失敗，請重試。","Échec de la génération. Réessayez.","生成できませんでした。再試行してください。","Ошибка генерации. Повторите попытку.","Tạo thất bại. Hãy thử lại."],
  busy: ["Service temporarily unavailable. Try again later.","服务暂不可用，请稍后重试。","服務暫時無法使用，請稍後重試。","Service temporairement indisponible.","一時的に利用できません。","Сервис временно недоступен.","Dịch vụ tạm thời không khả dụng."],
  policy: ["Content blocked. Revise the prompt or reference media.","内容未通过审核，请修改提示词或素材。","內容未通過審核，請修改提示詞或素材。","Contenu bloqué. Modifiez le texte ou les médias.","内容が制限されています。指示文か素材を変更してください。","Контент отклонён. Измените запрос или материалы.","Nội dung bị chặn. Hãy đổi mô tả hoặc tư liệu."],
  person: ["Choose a reference image without real people.","请更换不含真人的参考图片。","請更換不含真人的參考圖片。","Utilisez une image sans personne réelle.","実在の人物を含まない画像に変更してください。","Выберите изображение без реальных людей.","Chọn ảnh không có người thật."],
  duration: ["Unsupported duration.","时长不符合要求。","時長不符合要求。","Durée non prise en charge.","長さが無効です。","Недопустимая длительность.","Thời lượng không hợp lệ."],
  limit: ["Too many reference files.","参考素材数量超限。","參考素材數量超限。","Trop de fichiers de référence.","参照ファイルが多すぎます。","Слишком много файлов.","Quá nhiều tệp tham chiếu."],
  media: ["Check the file format, dimensions and duration.","请检查素材格式、尺寸和时长。","請檢查素材格式、尺寸和時長。","Vérifiez le format, les dimensions et la durée.","素材の形式、寸法、長さを確認してください。","Проверьте формат, размеры и длительность.","Kiểm tra định dạng, kích thước và thời lượng."],
  link: ["Provide an accessible media URL.","请提供可访问的素材链接。","請提供可存取的素材連結。","Fournissez une URL accessible.","アクセス可能な素材の URL を指定してください。","Укажите доступный URL файла.","Cung cấp URL tư liệu có thể truy cập."],
  unknown: ["Submission unconfirmed. Check the task before retrying.","提交结果未确认，请先核对任务，勿重复提交。","提交結果未確認，請先核對任務，勿重複提交。","Envoi non confirmé. Vérifiez la tâche avant de réessayer.","送信未確認です。再送前にタスクを確認してください。","Отправка не подтверждена. Сначала проверьте задачу.","Chưa xác nhận. Kiểm tra tác vụ trước khi gửi lại."],
  invalid: ["Check the request parameters and reference media.","请检查请求参数和参考素材。","請檢查請求參數和參考素材。","Vérifiez les paramètres et les médias.","パラメータと素材を確認してください。","Проверьте параметры и материалы.","Kiểm tra tham số và tư liệu."],
  resolution: ["Unsupported or conflicting resolution.","分辨率不支持或存在冲突。","解析度不支援或有衝突。","Résolution non prise en charge ou incohérente.","解像度が無効または矛盾しています。","Разрешение не поддерживается или противоречиво.","Độ phân giải không hỗ trợ hoặc xung đột."],
  prompt: ["Shorten the prompt.","请缩短提示词。","請縮短提示詞。","Raccourcissez le texte.","指示文を短くしてください。","Сократите запрос.","Hãy rút ngắn mô tả."],
};
function language(ctx) {
  const h = ctx.requestHeaders || {};
  let best = "en", weight = 0;
  for (const part of String(h["Accept-Language"] || h["accept-language"] || "").toLowerCase().split(",")) {
    const match = part.trim().match(/^([a-z-]+|\*)(?:\s*;\s*q=(0(?:\.\d+)?|1(?:\.0+)?|\.\d+))?$/);
    if (!match) continue;
    const code = /^zh-(hant|tw|hk|mo)/.test(match[1]) ? "zh-TW" : match[1].split("-")[0];
    const q = match[2] === undefined ? 1 : Number(match[2]);
    if (q > weight && languages.includes(code)) { best = code; weight = q; }
  }
  return best;
}
function message(key, lang) {
  return phrases[key][Math.max(0,languages.indexOf(lang))];
}
function failure(body, lang) {
  const err = body.error || body.err_msg || body.fail_reason || body.message || body.detail || "";
  const text = String(err.message || err);
  for (const [pattern, key] of [[/维护|队列|排队/,"busy"],[/真人/,"person"],[/违规|敏感|审核/,"policy"],
    [/未确认/,"unknown"],[/时长不支持/,"duration"],[/超限/,"limit"],[/下载|外链/,"link"],
    [/尺寸|格式/,"media"],[/参数/,"invalid"],[/提示词过长/,"prompt"]]) {
    if (pattern.test(text)) return message(key,lang);
  }
  return message("failed", lang);
}
function headers(ctx, lang) {
  return {Authorization:"Bearer " + ctx.apiKey, "Content-Type":"application/json",
    "Accept-Language":lang, "X-IAPI-Mode":"aggregate-v1"};
}
function tier(model, source, current) {
  if (source === undefined) return current;
  if (typeof source !== "string") throw new Error("resolution");
  let value = source.toLowerCase();
  if (model === "minimax-h3" && value === "1440p") value = "2k";
  if (!specs[model].tiers.includes(value) || (current && current !== value)) throw new Error("resolution");
  return value;
}

export const meta = {
  apiVersion: 1, key: "si-video", version: "2.0.1", author: {name: "IAPI"},
  name: "IAPI Video",
  description: {en: "Video generation by resolution", zh: "按分辨率生成视频"},
  models: Object.keys(specs), protocols: ["openai_video"], fetchMode: "per_task",
  usageSchema: {
    resolution: {enum: TIERS, description: {en:"Output resolution",zh:"输出分辨率"}},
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
  const preset = specs[model];
  if (!preset || !preset.tiers || !raw || typeof raw !== "object" || Array.isArray(raw)) {
    throw new Error("Unsupported video request");
  }
  const body = {model, duration: Math.max(5, preset.minimum)};
  for (const source of [raw.metadata, raw]) {
    if (source === undefined) continue;
    if (!source || typeof source !== "object" || Array.isArray(source)) throw new Error("Invalid metadata");
    if (source.n !== undefined && source.n !== 1 && source.n !== "1") throw new Error("Only one output is supported");
    for (const seconds of [source.seconds, source.duration]) {
      if (seconds === undefined) continue;
      if (!(Number.isInteger(seconds) || (typeof seconds === "string" && /^[1-9][0-9]?$/.test(seconds))) ||
          Number(seconds) < preset.minimum || Number(seconds) > preset.maximum) throw new Error("Invalid video duration");
      if (body.seconds !== undefined && body.seconds !== Number(seconds)) throw new Error("Conflicting video durations");
      body.duration = body.seconds = Number(seconds);
    }
    body.resolution = tier(model,source.resolution,body.resolution);
    if (source.size !== undefined || source.quality !== undefined) throw new Error("resolution");
    if (source.input_video_seconds !== undefined) {
      const declared = source.input_video_seconds;
      if (!Number.isFinite(declared) || declared <= 0 || declared > preset.reference ||
          (body.input_video_seconds !== undefined && body.input_video_seconds !== declared)) throw new Error("duration");
      body.input_video_seconds = declared;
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
        if (body[key].length > (kind === "image" ? 50 : 10)) throw new Error("Too many references");
      }
    }
    for (const frame of ["first_frame", "last_frame"]) {
      const url = source[frame + "_url"] || source[frame];
      if (url) body[frame + "_url"] = mediaURL(url);
    }
  }
  body.resolution = body.resolution || preset.default;
  if (body.input_video_seconds && !(body.video_urls || []).length) throw new Error("invalid");
  if (model === "hailuo-2.3" && ![6,10].includes(body.duration)) throw new Error("duration");
  if (model === "muse-video" && ![5,8,10].includes(body.duration)) throw new Error("duration");
  const images = (body.image_urls || []).length + Number(!!body.first_frame_url) + Number(!!body.last_frame_url);
  const videos = (body.video_urls || []).length, audio = (body.audio_urls || []).length;
  if (model === "kling-pre-4.5" && (videos || audio || images > 2)) throw new Error("invalid");
  if (model === "pixverse-v7" && (images > 30 || videos > 5 || audio > 5 || (audio && !images && !videos))) throw new Error("invalid");
  if (model === "sd-2-6-flash" || model === "sd-2-6-flash-480p") {
    if (images > 10 || videos > 5 || audio > 5) throw new Error("Too many references");
    // Lingya aggregate-v1 uses the family name and selected resolution.
    body.model = "sd-2-6-flash";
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
      try {
        return {kind:"submit", model:ctx.model, action:"generate", requestBody:payload(ctx.model, ctx.body.value)};
      } catch (e) {
        const code = /duration/.test(e.message) ? "duration" : e.message === "resolution" ? "resolution" : "invalid";
        throw new Error(message(code, language(ctx)));
      }
    },
    render(ctx, task) {
      const statuses = {NOT_START: "queued", SUBMITTED: "queued", QUEUED: "queued", IN_PROGRESS: "in_progress", SUCCESS: "completed", FAILURE: "failed"};
      const result = {id: task.task_id, object: "video", status: statuses[task.status] || "unknown",
        model: ctx.model, created_at: task.created_at,
        progress: Number(String(task.progress || "0").replace("%", ""))};
      if (task.status === "SUCCESS") result.video_url = mediaURL(output(task.data));
      if (task.status === "FAILURE") result.error = {message: task.fail_reason || message("failed", language(ctx || {}))};
      return result;
    },
  },
};

function path(model) {
  return model.startsWith("sd-") ? "/api/videos" : "/v1/videos";
}

export function buildSubmitRequest(ctx) {
  const body = payload(ctx.model, ctx.requestBody);
  delete body.input_video_seconds;
  return {method: "POST", url: ctx.baseUrl + path(ctx.model) + (ctx.model.startsWith("sd-") ? "/generate" : ""),
    headers: headers(ctx, language(ctx)), body};
}

function reservation(ctx) {
  const body = payload(ctx.model, ctx.requestBody);
  const references = (body.video_urls || []).length;
  const limit = references ? specs[ctx.model].reference : 0;
  return {seconds:body.duration, references, resolution:body.resolution, limit, lang:language(ctx),
    input_video_seconds:limit ? (body.input_video_seconds || body.duration) : 0};
}

export function extractUsage(ctx) {
  if (ctx.usagePurpose === "billing_ratios") return null;
  const usage = reservation(ctx);
  return {resolution:usage.resolution, seconds: usage.seconds, input_video_seconds: usage.input_video_seconds};
}

export function parseSubmitResponse(ctx, response) {
  const id = response.body && response.body.id;
  if (typeof id !== "string" || !/^[a-zA-Z0-9_-]{1,160}$/.test(id)) throw new Error(failure(response.body || {},language(ctx)));
  return {taskId: id, taskData: {status: "queued"}, state: reservation(ctx)};
}

export function buildQueryRequest(ctx) {
  return {method: "GET", url: ctx.baseUrl + path(ctx.model) + "/" + encodeURIComponent(ctx.taskId),
    headers: headers(ctx, (ctx.state || {}).lang || "en")};
}

// Only the final authenticated response can settle the reference reservation.
function measuredReference(state, body) {
  const limit = state.limit;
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
  if (!Number.isInteger(seconds) || seconds < specs[ctx.model].minimum || seconds > specs[ctx.model].maximum) throw new Error("Invalid task duration");
  const resolution = tier(ctx.model,ctx.state.resolution);
  if (!resolution) throw new Error("Missing resolution");
  return {seconds, resolution, input_video_seconds:Math.round(measuredReference(ctx.state,body))};
}

export function parseTaskResult(ctx, body) {
  if (!body || body.id !== ctx.taskId) throw new Error("Unexpected video task");
  if (["failed", "timeout", "canceled", "cancelled", "expired"].includes(body.status)) {
    return {status: "FAILURE", reason: failure(body, ctx.state.lang)};
  }
  if (["completed", "succeeded"].includes(body.status)) {
    const result = {status: "SUCCESS", progress: "100%"};
    try {
      result.url = mediaURL(output(body));
      extractUsageOnComplete(ctx, result, body);
    } catch (error) {
      if (ctx.state.limit && !body.billing_usage && /Missing|Incomplete/.test(error.message)) {
        const since = ctx.state.awaitingSince || Date.now();
        if (Date.now() - since < 300000) return {status:"IN_PROGRESS",progress:"99%",state:{...ctx.state,awaitingSince:since}};
      }
      return {status:"FAILURE",reason:message("failed",ctx.state.lang)};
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

