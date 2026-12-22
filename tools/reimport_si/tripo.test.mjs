import assert from "node:assert/strict";
import fs from "node:fs";
import { createHash } from "node:crypto";
const raw = fs.readFileSync(new URL("tripo.js", import.meta.url));
assert.equal(createHash("sha256").update(raw).digest("hex"), "5223364de7f2390d6533de248e55e099136b7533bf84bf4573c079f30076d130");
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
    assert.equal(plugin.extractUsage(ctx),null);
    assert.equal(plugin.parseTaskResult(ctx,{code:0,data:{status:"success",output:{model_url:"https://example.org/m.glb"}}}).status,"SUCCESS");
  }
}
assert.throws(()=>plugin.native.textToModel({body:{kind:"json",value:{model:"sd3d-3.0",prompt:"cat"}}}));
