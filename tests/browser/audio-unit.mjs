import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
const path = new URL('../../src/flexsetu/voice_web/audio.js', import.meta.url);
const audio = await import('data:text/javascript;base64,' + Buffer.from(await readFile(path)).toString('base64'));
let tests = 0;
const pcm = new DataView(audio.encodePcm16(Float32Array.of(-1, -.5, 0, .5, 1, NaN)));
assert.deepEqual(Array.from({length:6},(_,i)=>pcm.getInt16(i*2,true)),[-32768,-16384,0,16384,32767,0]); tests++;
assert.deepEqual([...audio.mixMono([Float32Array.of(1,-1),Float32Array.of(-1,1)])],[0,0]); tests++;
for (const rate of [8000,16000,44100,48000,96000]) {
  const count = Math.floor(rate / 4);
  const source = Float32Array.from({length:count}, (_,i)=>Math.sin(i*2*Math.PI*440/rate));
  const stream = new audio.StreamingResampler(rate);
  const result = [];
  for(let i=0;i<count;i+=128) result.push(...stream.process(source.slice(i,i+128)));
  const whole = [...new audio.StreamingResampler(rate).process(source)];
  assert.equal(result.length,whole.length);
  assert.ok(Math.abs(result.length-4000)<=2);
  assert.ok(result.every((value,index)=>Math.abs(value-whole[index])<1e-4)); tests++;
}
assert.throws(()=>new audio.StreamingResampler(0)); tests++;
assert.throws(()=>audio.bytesToBase64(new ArrayBuffer(5000))); tests++;
for (const invalid of ['???','AA==','', 'A'.repeat(45001)]) { assert.throws(()=>audio.decodeOutput(invalid)); tests++; }
const little = Buffer.alloc(4); little.writeInt16LE(-32768); little.writeInt16LE(32767,2);
assert.deepEqual([...audio.decodeOutput(little.toString('base64'))],[-1,32767/32768]); tests++;
let stopped=0;
globalThis.AudioContext = class {
 state='running'; currentTime=0; destination={};
 async resume(){} async close(){this.state='closed';}
 createBuffer(){return {copyToChannel(){}};}
 createBufferSource(){return {connect(){},disconnect(){},start(){},stop(){stopped++;}};}
};
const playback=new audio.PcmPlayback(); await playback.unlock();
const chunk=Buffer.alloc(24000).toString('base64');
for(let i=0;i<4;i++)playback.enqueue(chunk);
assert.equal(playback.pendingSamples,48000);
assert.throws(()=>playback.enqueue(chunk),/fell behind/);
assert.equal(playback.pendingSamples,0); assert.equal(stopped,4); tests++;
await playback.close(); assert.equal(playback.context,null); tests++;
console.log(JSON.stringify({audio_unit_tests:tests,status:'passed'}));
