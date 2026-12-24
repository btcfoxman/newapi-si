import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const source=await readFile(new URL('./si-video.js',import.meta.url),'utf8');
const plugin=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));

for (const [model,resolution] of Object.entries({'sd-2-6':'720p','sd-2-6-1080p':'1080p','sd-2-6-4k':'4k','sd-2-6-flash-480p':'480p','sd-2-6-flash':'720p','sd-2-6-flash-1080p':'1080p'})) {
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

test('Muse Video 2 routes to Leo and settles only trusted reference usage',()=>{
 const ctx={model:'muse-video-2',baseUrl:'https://leo.example.test',apiKey:'fixture',requestBody:{prompt:'Ocean',seconds:'5',resolution:'720p',video_urls:['https://example.test/v.mp4']}};
 assert.ok(plugin.meta.models.includes(ctx.model));
 assert.equal(plugin.buildSubmitRequest(ctx).url,'https://leo.example.test/v1/videos');
 assert.equal(plugin.buildSubmitRequest(ctx).body.mode,undefined);
 Object.assign(ctx,plugin.parseSubmitResponse(ctx,{body:{id:'fixture-muse'}}));
 assert.deepEqual(ctx.state,{seconds:5,references:1,input_video_seconds:30});
 const body={id:ctx.taskId,status:'succeeded',video_url:'https://example.test/out.mp4',billing_usage:{version:1,input_video_seconds:4.065,input_video_seconds_source:'verified'}};
 assert.equal(plugin.parseTaskResult(ctx,body).status,'SUCCESS');
 assert.deepEqual(plugin.extractUsageOnComplete(ctx,{status:'SUCCESS'},body),{seconds:5,input_video_seconds:4.065});
 body.billing_usage.input_video_seconds_source='request';
 assert.equal(plugin.parseTaskResult(ctx,body).status,'FAILURE');
});

test('Muse Video 2 rejects unsupported modes, resolutions, durations and references',()=>{
 const ctx={model:'muse-video-2',baseUrl:'https://leo.example.test',apiKey:'fixture'};
 for(const requestBody of [{duration:3},{duration:4},{duration:31},{resolution:'1080p'},{mode:'i2v_first_last'},{first_frame:'https://example.test/a.png'},{quantity:2},{video_urls:Array(6).fill('https://example.test/v.mp4')},{image_urls:Array(21).fill('https://example.test/a.png')},{audio_urls:Array(6).fill('https://example.test/a.mp3')},{mode:'t2v',image_urls:['https://example.test/a.png']}]) {
  assert.throws(()=>plugin.buildSubmitRequest({...ctx,requestBody}));
 }
 const req=plugin.buildSubmitRequest({...ctx,requestBody:{mode:'reference_material',image_urls:Array(20).fill('https://example.test/a.png'),video_urls:Array(5).fill('https://example.test/v.mp4'),audio_urls:Array(5).fill('https://example.test/a.mp3')}});
 assert.equal(req.body.mode,'reference_material');
});

const v5source = await readFile(new URL('./si-video-v5.js', import.meta.url),'utf8');
const v5 = await import('data:text/javascript;base64,'+Buffer.from(v5source).toString('base64'));
test('aggregate and fixed Flash aliases agree on 480p without changing the default', () => {
  const call = (model, resolution) => v5.buildSubmitRequest({model, baseUrl:'https://example.test',
    apiKey:'fixture', requestBody:{prompt:'Ocean', duration:4, resolution}});
  const low = call('sd-2-6-flash-480p');
  assert.deepEqual(low, call('sd-2-6-flash','480p'));
  assert.equal(low.body.resolution,'480p');
  assert.equal(low.body.model,'sd-2-6-flash');
  assert.equal(low.headers['X-IAPI-Mode'],'aggregate-v1');
  assert.equal(call('sd-2-6-flash').body.resolution, '720p');
  assert.equal(call('sd-2-6-flash','1080p').body.resolution, '1080p');
  assert.throws(()=>call('sd-2-6-flash-480p','720p'));
});
