/* Browser-native PCM transport. No MediaRecorder/compressed audio is used. */
export const INPUT_RATE = 16000;
export const OUTPUT_RATE = 24000;
export const INPUT_FRAME_SAMPLES = 320; // 20 ms, 640 bytes of signed little-endian PCM.
export const MAX_INPUT_FRAME_BYTES = 4096;
export const MAX_SOCKET_BUFFER_BYTES = 65536;

export function mixMono(channels) {
  if (!channels.length) return new Float32Array(0);
  const count = Math.min(...channels.map(channel => channel.length));
  const mono = new Float32Array(count);
  for (const channel of channels) {
    for (let i = 0; i < count; i++) mono[i] += channel[i] / channels.length;
  }
  return mono;
}

export function encodePcm16(samples) {
  const buffer = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buffer);
  for (let i = 0; i < samples.length; i++) {
    const value = Number.isFinite(samples[i]) ? Math.max(-1, Math.min(1, samples[i])) : 0;
    view.setInt16(i * 2, Math.round(value < 0 ? value * 32768 : value * 32767), true);
  }
  return buffer;
}

export class StreamingResampler {
  constructor(inputRate, outputRate = INPUT_RATE) {
    if (!Number.isFinite(inputRate) || inputRate < 8000 || inputRate > 192000 ||
        !Number.isFinite(outputRate) || outputRate < 8000 || outputRate > 48000) {
      throw new Error("Unsupported device sample rate.");
    }
    this.ratio = inputRate / outputRate;
    this.position = 0;
    this.tail = new Float32Array(0);
  }

  process(samples) {
    if (!(samples instanceof Float32Array) || samples.length > 32768) {
      throw new Error("Invalid capture block.");
    }
    const source = new Float32Array(this.tail.length + samples.length);
    source.set(this.tail);
    source.set(samples, this.tail.length);
    const output = [];
    while (this.position + 1 < source.length) {
      const index = Math.floor(this.position);
      const fraction = this.position - index;
      output.push(source[index] * (1 - fraction) + source[index + 1] * fraction);
      this.position += this.ratio;
    }
    const consumed = Math.min(Math.floor(this.position), source.length);
    this.tail = source.slice(consumed);
    this.position -= consumed;
    return Float32Array.from(output);
  }
}

export function bytesToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  if (bytes.length > MAX_INPUT_FRAME_BYTES || bytes.length % 2) throw new Error("Invalid PCM frame.");
  return btoa(String.fromCharCode(...bytes));
}

export function decodeOutput(base64) {
  if (typeof base64 !== "string" || base64.length > 45000 ||
      !/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(base64)) {
    throw new Error("Invalid playback audio.");
  }
  const raw = atob(base64);
  if (!raw.length || raw.length > 32768 || raw.length % 2) throw new Error("Invalid playback PCM.");
  const bytes = Uint8Array.from(raw, value => value.charCodeAt(0));
  const view = new DataView(bytes.buffer);
  return Float32Array.from({length: bytes.length / 2}, (_, index) => view.getInt16(index * 2, true) / 32768);
}

export class PcmPlayback {
  constructor(onError = () => {}) {
    this.context = null;
    this.nodes = new Map();
    this.nextTime = 0;
    this.pendingSamples = 0;
    this.maxSamples = OUTPUT_RATE * 2;
    this.onError = onError;
  }

  async unlock() {
    if (!this.context || this.context.state === "closed") {
      this.context = new AudioContext();
      this.nextTime = 0;
    }
    await this.context.resume();
    if (this.context.state !== "running") throw new Error("Press Resume audio to allow playback.");
  }

  get playing() { return this.nodes.size > 0; }

  enqueue(base64) {
    const samples = decodeOutput(base64);
    if (!this.context || this.context.state !== "running") {
      throw new Error("Playback is paused. Press Resume audio.");
    }
    if (this.pendingSamples + samples.length > this.maxSamples || this.nodes.size >= 64) {
      this.flush();
      throw new Error("Audio playback fell behind; stale audio was cleared.");
    }
    const buffer = this.context.createBuffer(1, samples.length, OUTPUT_RATE);
    buffer.copyToChannel(samples, 0);
    const source = this.context.createBufferSource();
    source.buffer = buffer;
    source.connect(this.context.destination);
    this.nodes.set(source, samples.length);
    this.pendingSamples += samples.length;
    source.onended = () => {
      const length = this.nodes.get(source);
      if (length !== undefined) {
        this.pendingSamples -= length;
        this.nodes.delete(source);
      }
      source.disconnect();
    };
    this.nextTime = Math.max(this.nextTime, this.context.currentTime + 0.015);
    source.start(this.nextTime);
    this.nextTime += samples.length / OUTPUT_RATE;
  }

  flush() {
    const sources = [...this.nodes.keys()];
    this.nodes.clear();
    this.pendingSamples = 0;
    this.nextTime = 0;
    for (const source of sources) {
      try { source.stop(); } catch { /* Already ended. */ }
      source.disconnect();
    }
  }

  async close() {
    this.flush();
    const context = this.context;
    this.context = null;
    if (context && context.state !== "closed") await context.close();
  }
}

export class PcmMicrophone {
  constructor(onChunk, onEnded = () => {}) {
    this.onChunk = onChunk;
    this.onEnded = onEnded;
    this.stream = null;
    this.context = null;
    this.node = null;
    this.source = null;
    this.silencer = null;
    this.muted = false;
    this.stopping = false;
  }

  async start() {
    if (this.stream) return;
    if (!navigator.mediaDevices?.getUserMedia || !globalThis.AudioWorkletNode) {
      throw new Error("This browser cannot stream a microphone. Use text input instead.");
    }
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({audio: {
        channelCount: {ideal: 1}, echoCancellation: true, noiseSuppression: true, autoGainControl: true
      }});
      this.context = new AudioContext();
      await this.context.audioWorklet.addModule(new URL("./pcm-worklet.js", import.meta.url));
      this.source = this.context.createMediaStreamSource(this.stream);
      this.node = new AudioWorkletNode(this.context, "flexsetu-pcm", {numberOfInputs: 1, numberOfOutputs: 1});
      this.silencer = this.context.createGain();
      this.silencer.gain.value = 0;
      this.source.connect(this.node);
      this.node.connect(this.silencer);
      this.silencer.connect(this.context.destination);
      this.node.port.onmessage = ({data}) => {
        if (!this.muted && !this.stopping && data?.pcm instanceof ArrayBuffer &&
            data.pcm.byteLength <= MAX_INPUT_FRAME_BYTES) this.onChunk(data.pcm, data.rms);
      };
      for (const track of this.stream.getTracks()) {
        track.onended = () => {
          if (!this.stopping) {
            this.stop().finally(() => this.onEnded("The microphone was disconnected. Text input is still available."));
          }
        };
      }
      await this.context.resume();
    } catch (error) {
      await this.stop();
      throw error;
    }
  }

  mute(value) {
    this.muted = Boolean(value);
  }

  async stop() {
    this.stopping = true;
    if (this.node) {
      this.node.port.onmessage = null;
      this.node.disconnect();
    }
    this.source?.disconnect();
    this.silencer?.disconnect();
    for (const track of this.stream?.getTracks() || []) {
      track.onended = null;
      track.stop();
    }
    const context = this.context;
    this.stream = this.context = this.node = this.source = this.silencer = null;
    if (context && context.state !== "closed") await context.close();
    this.stopping = false;
  }
}
