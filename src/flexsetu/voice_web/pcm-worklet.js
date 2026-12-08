import {StreamingResampler, mixMono, encodePcm16, INPUT_FRAME_SAMPLES} from "./audio.js";

class FlexSetuPcm extends AudioWorkletProcessor {
  constructor() {
    super();
    this.resampler = new StreamingResampler(sampleRate);
    this.pending = [];
  }

  process(inputs) {
    const mono = mixMono(inputs[0] || []);
    const converted = this.resampler.process(mono);
    this.pending.push(...converted);
    while (this.pending.length >= INPUT_FRAME_SAMPLES) {
      const frame = Float32Array.from(this.pending.splice(0, INPUT_FRAME_SAMPLES));
      const rms = Math.sqrt(frame.reduce((sum, value) => sum + value * value, 0) / frame.length);
      const pcm = encodePcm16(frame);
      this.port.postMessage({pcm, rms}, [pcm]);
    }
    return true;
  }
}

registerProcessor("flexsetu-pcm", FlexSetuPcm);
