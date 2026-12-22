import assert from "node:assert/strict";
import fs from "node:fs";
import { createHash } from "node:crypto";
const raw = fs.readFileSync(new URL("tripo.js", import.meta.url));
assert.equal(createHash("sha256").update(raw).digest("hex"), "a4783bd8a25cb475f62edb64310f7a62303d73d8d33b7102fac1259ac74f0dae");
const plugin = await import("data:text/javascript;base64," + raw.toString("base64"));
assert.equal(plugin.meta.routes.length, 3);
for (const route of plugin.meta.routes.filter(r => r.type === "submit")) {
  for (const model of route.models) {
    const value = route.decode === "imageToModel" ? {model,input:"https://example.org/cat.jpg"} : {model,prompt:"cat"};
    const decode = v => plugin.native[route.decode]({body:{kind:"json",value:v}});
    const intent = decode(value);
    const ctx = {...intent,baseUrl:"https://test.example",apiKey:"test"};
    const submit = plugin.buildSubmitRequest(ctx);
    assert.equal(submit.url,ctx.baseUrl+route.path);
    assert.deepEqual(submit.body,value);
    assert.throws(()=>decode({...value,n:2}));
    assert.deepEqual(plugin.extractUsage(ctx),{requests:1});
    assert.deepEqual(plugin.extractUsageOnComplete({taskId:"test"},{status:"SUCCESS"},{data:{task_id:"test",status:"success"}}),{requests:1});
    assert.equal(plugin.parseTaskResult(ctx,{code:0,data:{status:"success",output:{model_url:"https://example.org/m.glb"}}}).status,"SUCCESS");
  }
}
assert.throws(()=>plugin.native.textToModel({body:{kind:"json",value:{model:"sd3d-3.0",prompt:"cat"}}}));

const decodeImage = (input, model = "sd3d-3.0") => plugin.native.imageToModel({body:{kind:"json",value:{model,input}}});
const url = "https://example.org/front.jpg";
for (const input of [{front:url}, {left:url,front:url}, {front:url,back:url,left:url,right:url,top:url,bottom:url}]) {
  const ctx = {...decodeImage(input),baseUrl:"https://test.example",apiKey:"test"};
  assert.deepEqual(plugin.buildSubmitRequest(ctx).body, {model:"sd3d-3.0",input});
  assert.deepEqual(plugin.extractUsage(ctx), {requests:1});
  assert.throws(()=>decodeImage(input, "tripo-p2"));
}
for (const input of [{}, {left:url}, {front:url,top:1}, {front:url,url}, {front:url,other:url}, {front:"file:///x"}]) {
  assert.throws(()=>decodeImage(input));
}
