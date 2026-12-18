import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source=await readFile(new URL('./si-video.js',import.meta.url),'utf8');
const plugin=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));

for (const [model,resolution] of Object.entries({'sd-2-6':'720p','sd-2-6-1080p':'1080p','sd-2-6-4k':'4k','sd-2-6-flash':'720p','sd-2-6-flash-1080p':'1080p'})) {
 test(model+' routes to Lingya with verified reference settlement',()=>{
  const ctx={model,baseUrl:'https://example.test',apiKey:'fixture',requestBody:{prompt:'Ocean',duration:4,resolution,video_urls:['https://example.test/input.mp4']}};
  const req=plugin.buildSubmitRequest(ctx);
  assert.equal(req.url,'https://example.test/api/videos/generate');
  assert.equal(req.body.resolution,resolution);
  Object.assign(ctx,plugin.parseSubmitResponse(ctx,{body:{id:'fixture-task'}}));
  const body={id:ctx.taskId,status:'succeeded',video_url:'https://example.test/output.mp4',billing_usage:{version:1,input_video_seconds:2.5,input_video_seconds_source:'verified'}};
  const result=plugin.parseTaskResult(ctx,body);
  assert.equal(result.status,'SUCCESS');
  assert.deepEqual(plugin.extractUsageOnComplete(ctx,result,body),{seconds:4,input_video_seconds:2.5});
  delete body.billing_usage;assert.equal(plugin.parseTaskResult(ctx,body).status,'FAILURE');
 });
}

test('Flash rejects a sixth video and preserves an explicit frame mode',()=>{
 const ctx={model:'sd-2-6-flash',baseUrl:'https://example.test',apiKey:'fixture',requestBody:{prompt:'Ocean',duration:4,video_urls:Array(6).fill('https://example.test/v.mp4')}};
 assert.throws(()=>plugin.buildSubmitRequest(ctx),/Too many/);
 ctx.requestBody={prompt:'Ocean',mode:'i2v_first_last',image_urls:['https://example.test/a.png','https://example.test/b.png']};
 assert.equal(plugin.buildSubmitRequest(ctx).body.mode,'i2v_first_last');
});

test('existing model preset and reservation remain unchanged',()=>{
 const ctx={model:'sd-2-5',requestBody:{prompt:'Ocean',duration:6,video_urls:['https://example.test/v.mp4']}};
 assert.deepEqual(plugin.extractUsage(ctx),{seconds:6,input_video_seconds:30});
});
