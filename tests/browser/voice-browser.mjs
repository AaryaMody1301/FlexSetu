/* Real Chromium/AudioWorklet, synthetic microphone; routed provider/session events.
 * Actual Gemini recognition is deliberately not measured by this test. */
import assert from 'node:assert/strict';
import {existsSync, mkdirSync, writeFileSync} from 'node:fs';
import {spawn} from 'node:child_process';
import {createServer} from 'node:net';
import {tmpdir} from 'node:os';
import {isAbsolute, join} from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';
const modulePath=process.env.FLEXSETU_PLAYWRIGHT_MODULE || 'playwright';
const {chromium}=await import(isAbsolute(modulePath)?pathToFileURL(modulePath).href:modulePath);
const artifactDir=process.env.FLEXSETU_BROWSER_ARTIFACTS || join(tmpdir(),'flexsetu-browser-evidence');
mkdirSync(artifactDir,{recursive:true});
const wav=join(artifactDir,'synthetic-mic.wav');
const rate=48000, samples=rate*60, bytes=Buffer.alloc(44+samples*2);
bytes.write('RIFF');bytes.writeUInt32LE(bytes.length-8,4);bytes.write('WAVEfmt ',8);bytes.writeUInt32LE(16,16);
bytes.writeUInt16LE(1,20);bytes.writeUInt16LE(1,22);bytes.writeUInt32LE(rate,24);bytes.writeUInt32LE(rate*2,28);
bytes.writeUInt16LE(2,32);bytes.writeUInt16LE(16,34);bytes.write('data',36);bytes.writeUInt32LE(samples*2,40);
for(let i=0;i<samples;i++)bytes.writeInt16LE(Math.round(Math.sin(i*2*Math.PI*440/rate)*9000),44+i*2);
writeFileSync(wav,bytes);
let server;
let base=process.env.FLEXSETU_BROWSER_BASE_URL;
if(!base){
 const port=await new Promise(resolve=>{const s=createServer();s.listen(0,'127.0.0.1',()=>{const port=s.address().port;s.close(()=>resolve(port));});});
 base=`http://127.0.0.1:${port}`;
 server=spawn(process.env.FLEXSETU_TEST_PYTHON || 'python',['-m','uvicorn','flexsetu.main:app','--host','127.0.0.1','--port',String(port)],
   {cwd:fileURLToPath(new URL('../..',import.meta.url)),env:{...process.env,FLEXSETU_MODE:'offline'},stdio:['ignore','pipe','pipe']});
 let log='';server.stdout.on('data',b=>log+=b);server.stderr.on('data',b=>log+=b);
 let ready=false;
 for(let i=0;i<100;i++){try{if((await fetch(base+'/healthz')).ok){ready=true;break;}}catch{}await delay(100);}
 if(!ready){server.kill();throw Error('Uvicorn failed: '+log.slice(-2000));}
}
const executable=process.env.FLEXSETU_CHROMIUM_EXECUTABLE || ['/usr/bin/chromium','/usr/bin/google-chrome','/opt/google/chrome/chrome'].find(existsSync);
const browser=await chromium.launch({executablePath:executable,headless:true,args:['--no-sandbox','--use-fake-device-for-media-stream',`--use-file-for-fake-audio-capture=${wav}`]}).catch(error=>{server?.kill('SIGTERM');throw error;});
const report={browser:'Chromium',provider:'controlled routed events, no external inference',tests:[],audio_frames:0};
const add=name=>{report.tests.push(name);console.log('PASS '+name);};
async function setup(context,{denied=false}={}){
 if(!denied)await context.grantPermissions(['microphone'],{origin:base});
 await context.addInitScript(()=>{
   const original=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
   window.__streams=[];
   navigator.mediaDevices.getUserMedia=async(...args)=>{const stream=await original(...args);window.__streams.push(stream);return stream;};
   const Native=window.WebSocket;
   window.WebSocket=class extends Native { constructor(...args) { super(...args); return new Proxy(this, {get(target,key) { if(key==='bufferedAmount' && window.__forceBackpressure)return 70000; const value=Reflect.get(target,key,target); return typeof value==='function'?value.bind(target):value; },set(target,key,value){return Reflect.set(target,key,value,target);}}); }};
 });
 const page=await context.newPage(); const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.route('**/v1/voice/capabilities',route=>route.fulfill({json:{mode:'offline'}}));
 let current={session_id:'ui-test-session',customer_id:'CUSTOMER-A',language:'en',mode:'offline',state:'LISTENING',turn_id:'turn-1',question:{id:'minimum-A',kind:'minimum',order_id:'A',prompt:'How many units do you need today?'},original_order:{quantity:40,original_due_at:'2026-12-01T18:00:00Z'},readback:null,proposal_hash:null,proposal_version:0,preview:null};
 await page.route('**/v1/voice/sessions',route=>route.fulfill({json:{session_id:'ui-test-session',token:'test-token-not-a-real-credential',view:current}}));
 const stats={frames:0,pcmNonzero:false,interrupts:0,end:0,audioEnd:0,confirm:0}; let channel;
 await page.routeWebSocket('**/v1/voice/sessions/*/stream',ws=>{
  channel=ws;
  const state=()=>ws.send(JSON.stringify({type:'state',view:current}));
  ws.onMessage(raw=>{
   const message=JSON.parse(raw);
   if(message.type==='authenticate'){assert.equal(message.token,'test-token-not-a-real-credential');state();}
   if(message.type==='audio'){
    const pcm=Buffer.from(message.data,'base64');assert.equal(pcm.length,640);assert.equal(pcm.length%2,0);
    stats.frames++;stats.pcmNonzero ||= pcm.some(b=>b!==0);
   }
   if(message.type==='audio_end')stats.audioEnd++;
   if(message.type==='text'){
    assert.equal(message.turn_id,current.turn_id);
    ws.send(JSON.stringify({type:'provider',event:{kind:'text',turn_id:current.turn_id,text:message.text}}));
    current={...current,state:'READBACK_PENDING',readback:'A: 20 units by 2026-12-01T18:00:00Z; remaining 20 by 2026-12-02T18:00:00Z. No substitution.',proposal_hash:'proposal-v1',proposal_version:1};state();
   }
   if(message.type==='readback_ack'){assert.equal(message.proposal_hash,current.proposal_hash);current={...current,state:'CONFIRMATION_PENDING'};state();}
   if(message.type==='confirm'){assert.equal(message.proposal_hash,current.proposal_hash);assert.equal(message.proposal_version,1);assert.equal(message.turn_id,current.turn_id);stats.confirm++;current={...current,state:'PROPOSAL_READY',preview:{authorized_for_execution:false,original_on_time_unit_fill:0.6},next_customer:'CUSTOMER-B'};state();}
   if(message.type==='interrupt'){stats.interrupts++;const old=current.turn_id;current={...current,state:'LISTENING',turn_id:'turn-'+(stats.interrupts+1),readback:null,proposal_hash:null};ws.send(JSON.stringify({type:'provider',event:{kind:'interrupted',turn_id:old}}));state();}
   if(message.type==='end'){stats.end++;ws.send(JSON.stringify({type:'closed'}));}
  });
 });
 await page.goto(base+'/voice');
 await page.evaluate(()=>{const Native=window.WebSocket;window.WebSocket=class extends Native {constructor(...args){super(...args);return new Proxy(this,{get(target,key){if(key==='bufferedAmount' && window.__forceBackpressure)return 70000;const value=Reflect.get(target,key,target);return typeof value==='function'?value.bind(target):value;},set(target,key,value){return Reflect.set(target,key,value,target);}});}};});
 await page.getByRole('button',{name:'Start session',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('#connection').textContent==='Connected');
 return {page,stats,errors,get channel(){return channel;},get current(){return current;}};
}
try{
 const context=await browser.newContext({viewport:{width:1280,height:900}});
 const fixture=await setup(context);const{page,stats,errors}=fixture;
 await page.getByLabel('Text fallback').fill('Send twenty today and remaining twenty tomorrow.');
 await page.getByRole('button',{name:'Send message',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('#state').textContent==='READBACK PENDING');
 assert.equal(await page.locator('#confirm').isDisabled(),true);
 await page.locator('#reviewed').check();await page.locator('#confirm').waitFor({state:'visible'});
 await page.waitForFunction(()=>!document.querySelector('#confirm').disabled);
 await page.locator('#confirm').click();await page.waitForFunction(()=>document.querySelector('#state').textContent==='PROPOSAL READY');
 assert.equal(stats.confirm,1);add('Exact readback acknowledgement and explicit hash-bound confirmation');
 assert.match(await page.locator('#preview').textContent(),/false/);
 assert.equal(await page.locator('#confirm').isDisabled(),true);add('No duplicate confirmation control');
 await page.getByRole('button',{name:'End conversation',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('#connection').textContent==='Disconnected');
 assert.equal(await page.locator('#input-transcript').textContent(),'');add('End clears transient transcripts');
 await context.close();

 const audioContext=await browser.newContext({viewport:{width:1280,height:900}});
 const audioFixture=await setup(audioContext);const p=audioFixture.page;
 await p.getByRole('button',{name:'Start microphone',exact:true}).click();
 await p.waitForFunction(()=>document.querySelector('#permission').textContent==='Allowed');
 for(let i=0;i<80&&audioFixture.stats.frames<5;i++)await delay(100);
 assert.ok(audioFixture.stats.frames>=5);assert.ok(audioFixture.stats.pcmNonzero);add('Actual synthetic microphone → AudioWorklet → 640-byte PCM16 frames');
 await p.locator('#mute').click();await delay(100);const mutedCount=audioFixture.stats.frames;await delay(180);assert.equal(audioFixture.stats.frames,mutedCount);add('Mute suppresses microphone transmission');
 await p.locator('#mute').click();await delay(200);assert.ok(audioFixture.stats.frames>mutedCount);
 // A real output AudioBuffer is queued, then microphone activity must barge in.
 audioFixture.channel.send(JSON.stringify({type:'provider',event:{kind:'audio',turn_id:audioFixture.current.turn_id,audio_base64:Buffer.alloc(24000).toString('base64')}}));
 for(let i=0;i<40&&!audioFixture.stats.interrupts;i++)await delay(100);
 assert.ok(audioFixture.stats.interrupts>0);add('Microphone barge-in cancels queued playback and advances turn');
 const oldTurn='turn-1';
 audioFixture.channel.send(JSON.stringify({type:'provider',event:{kind:'input_transcript',turn_id:oldTurn,text:'stale 999'}}));await delay(100);
 assert.doesNotMatch(await p.locator('#input-transcript').textContent(),/stale 999/);add('Cancelled-turn transcript ignored');
 await p.evaluate(()=>{window.__forceBackpressure=true;});
 await p.waitForFunction(()=>document.querySelector('#message').textContent.includes('cannot keep up'),null,{timeout:5000});add('WebSocket backpressure stops capture');
 await p.evaluate(()=>{window.__forceBackpressure=false;});
 await p.getByRole('button',{name:'Start microphone',exact:true}).click();await p.waitForFunction(()=>document.querySelector('#permission').textContent==='Allowed');
 await p.getByRole('button',{name:'Stop microphone',exact:true}).click();
 assert.ok(await p.evaluate(()=>window.__streams.every(s=>s.getTracks().every(t=>t.readyState==='ended'))));add('Stop releases actual browser media tracks');
 for(let i=0;i<6;i++)audioFixture.channel.send(JSON.stringify({type:'provider',event:{kind:'audio',turn_id:audioFixture.current.turn_id,audio_base64:Buffer.alloc(24000).toString('base64')}}));
 await p.waitForFunction(()=>document.querySelector('#message').textContent.includes('fell behind'));add('Bounded playback queue clears stale audio on overflow');
 await p.getByRole('button',{name:'Start microphone',exact:true}).click();await p.waitForFunction(()=>document.querySelector('#permission').textContent==='Allowed');
 await p.evaluate(()=>{const t=window.__streams.at(-1).getAudioTracks()[0];t.stop();t.dispatchEvent(new Event('ended'));});
 await p.waitForFunction(()=>document.querySelector('#permission').textContent==='Device disconnected');add('Device-ended event releases audio and offers text fallback');
 await p.getByLabel('Text fallback').fill('<img src=x onerror="window.compromised=true">');await p.locator('#send').click();await delay(100);
 assert.equal(await p.locator('#output-transcript img').count(),0);assert.equal(await p.evaluate(()=>window.compromised),undefined);add('Untrusted text is displayed without HTML execution');
 await p.getByRole('button',{name:'End conversation',exact:true}).click();await delay(150);
 report.audio_frames=audioFixture.stats.frames;assert.deepEqual(audioFixture.errors,[]);await audioContext.close();

 const errorContext=await browser.newContext();const failure=await setup(errorContext);
 failure.channel.send(JSON.stringify({type:'provider',event:{kind:'error',turn_id:failure.current.turn_id,text:'Synthetic quota exhausted.'}}));
 failure.channel.send(JSON.stringify({type:'closed'}));
 await failure.page.waitForFunction(()=>document.querySelector('#connection').textContent==='Disconnected');
 assert.match(await failure.page.locator('#message').textContent(),/quota exhausted/);
 add('Provider quota error remains visible after disconnect');await errorContext.close();

 const deniedContext=await browser.newContext();const denied=await setup(deniedContext,{denied:true});
 const cdp=await deniedContext.newCDPSession(denied.page);
 await cdp.send('Browser.setPermission',{permission:{name:'microphone'},setting:'denied',origin:base});
 await denied.page.locator('#mic').click();await denied.page.waitForFunction(()=>document.querySelector('#permission').textContent==='Denied');
 assert.equal(await denied.page.locator('#text').isDisabled(),false);add('Browser microphone permission denial preserves text fallback');await deniedContext.close();

 const mobile=await browser.newContext({viewport:{width:375,height:812},isMobile:true,hasTouch:true});const m=await setup(mobile);
 assert.ok(await m.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await m.page.screenshot({path:join(artifactDir,'mobile.png'),fullPage:true});add('375px mobile viewport has no horizontal overflow');
 await m.page.locator('#end').click();await mobile.close();
 const realContext=await browser.newContext({viewport:{width:1280,height:900}});
 const real=await realContext.newPage();const realErrors=[];real.on('pageerror',e=>realErrors.push(e.message));
 await real.goto(base+'/voice');await real.locator('#start').click();
 await real.waitForFunction(()=>document.querySelector('#connection').textContent==='Connected');
 await real.locator('#text').fill('Send twenty today and the remaining twenty tomorrow.');await real.locator('#send').click();
 await real.waitForFunction(()=>document.querySelector('#state').textContent==='READBACK PENDING');
 await real.locator('#reviewed').check();await real.waitForFunction(()=>!document.querySelector('#confirm').disabled);
 await real.locator('#reviewed').uncheck();assert.equal(await real.locator('#confirm').isDisabled(),true);
 await real.locator('#reviewed').check();await real.locator('#confirm').click();
 await real.waitForFunction(()=>document.querySelector('#state').textContent==='PROPOSAL READY');
 await real.locator('#continue').click();await real.waitForFunction(()=>document.querySelector('#customer').value==='CUSTOMER-B' && document.querySelector('#connection').textContent==='Connected');
 await real.locator('#text').fill('Send ten today and the remaining twenty tomorrow.');await real.locator('#send').click();
 await real.waitForFunction(()=>document.querySelector('#state').textContent==='READBACK PENDING');
 await real.locator('#reviewed').check();await real.waitForFunction(()=>!document.querySelector('#confirm').disabled);await real.locator('#confirm').click();
 await real.waitForFunction(()=>document.querySelector('#state').textContent==='PROPOSAL READY');
 const preview=JSON.parse(await real.locator('#preview').textContent());
 assert.equal(preview.valid,true);assert.equal(preview.authorized_for_execution,false);assert.equal(preview.weighted_unmet_minimum,0);assert.equal(preview.original_on_time_unit_fill,0.6);
 assert.equal(preview.allocations.filter(a=>a.arrival_bucket===0).reduce((n,a)=>n+a.quantity,0),10);
 assert.deepEqual(realErrors,[]);add('Actual backend A→B browser continuation preserves confirmed overlay and independently solved 60% fill');
 await real.locator('#end').click();await realContext.close();
 assert.deepEqual(errors,[]);report.status='passed';
 writeFileSync(join(artifactDir,'browser-results.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));
}finally{await browser.close();if(server)server.kill('SIGTERM');}
