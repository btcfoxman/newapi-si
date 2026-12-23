import assert from "node:assert/strict";
import fs from "node:fs";
import { createHash } from "node:crypto";
const raw = fs.readFileSync(new URL("tripo.js", import.meta.url));
assert.equal(createHash("sha256").update(raw).digest("hex"), "d72d43eefcbc3ab4ed31aa157dbb0a3080fcbb6d63a21294e4009a79e811f240");
const plugin = await import("data:text/javascript;base64," + raw.toString("base64"));
assert.equal(plugin.meta.routes.length, 4);
for (const route of plugin.meta.routes.filter(r => r.type === "submit")) {
  for (const model of route.models) {
    const value = route.decode === "multiviewToModel" ? {model, inputs: [{front:"https://example.org/f"}, {top:"https://example.org/t"}]} : route.decode === "imageToModel" ? {model,input:"https://example.org/cat.jpg"} : {model,prompt:"cat"};
    const decode = v => plugin.native[route.decode]({body:{kind:"json",value:v}});
    const intent = decode(value);
    const ctx = {...intent,baseUrl:"https://test.example",apiKey:"test"};
    const submit = plugin.buildSubmitRequest(ctx);
    assert.equal(submit.url,ctx.baseUrl+route.path);
    assert.deepEqual(submit.body,value);
    const options = {geometry_quality:"detailed",texture:false,texture_quality:"detailed",smoothness:"micro"};
    const intentWithOptions = decode({...value,...options});
    assert.deepEqual(plugin.buildSubmitRequest({...ctx,...intentWithOptions}).body, {...value,...options});
    for (const invalid of [{texture:0},{texture:null},{geometry_quality:"high"},{texture_quality:"none"},{smoothness:"auto"}])
      assert.throws(()=>decode({...value,...invalid}));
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

const multi = (inputs,model="sd3d-3.0") => plugin.native.multiviewToModel({body:{kind:"json",value:{model,inputs}}});
assert.deepEqual(multi([url,null,url,""]).requestBody.inputs,[{front:url},{back:url}]);
assert.throws(()=>multi([{front:url},{right:url}],"tripo-p2"));
for (const invalid of [[url], [url,null,null,null], [{front:url},{front:url}], [{front:url},{other:url}], [{left:url},{top:url}]])
  assert.throws(()=>multi(invalid));
