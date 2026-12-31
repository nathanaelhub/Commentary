// Plays the announcers' sound without gaps, and knows how much has been heard.

const HEAD_START = 0.1; // seconds of cushion before a line begins, so late pieces still fit
const FADE = 0.01; // stopping dead makes a click

export class SoundPlayer {
  #context;
  #lines = new Map();
  #nextFrame = 0; // where the next piece starts, in the device's samples

  constructor(context) {
    this.#context = context;
  }

  start(lineId, sampleRate) {
    if (this.#lines.has(lineId)) this.cut(lineId);
    const gain = this.#context.createGain();
    gain.connect(this.#context.destination);
    this.#lines.set(lineId, {
      gain,
      convert: new Converter(sampleRate, this.#context.sampleRate),
      sources: new Set(),
      pieces: [], // {from, to} in the device's samples
      ended: false,
    });
  }

  add(lineId, pcm) {
    const line = this.#lines.get(lineId);
    if (!line) return; // cut, or begun before this page was listening
    const samples = line.convert.next(pcm);
    if (!samples.length) return;

    const { sampleRate, currentTime } = this.#context;
    const now = Math.ceil(currentTime * sampleRate);
    if (this.#nextFrame < now) this.#nextFrame = now + Math.round(HEAD_START * sampleRate);
    const from = this.#nextFrame;
    this.#nextFrame += samples.length;
    line.pieces.push({ from, to: this.#nextFrame });

    const buffer = this.#context.createBuffer(1, samples.length, sampleRate);
    buffer.copyToChannel(samples, 0);
    const source = this.#context.createBufferSource();
    source.buffer = buffer;
    source.connect(line.gain);
    source.onended = () => line.sources.delete(source);
    source.start(from / sampleRate);
    line.sources.add(source);
  }

  end(lineId) {
    const line = this.#lines.get(lineId);
    if (line) line.ended = true;
  }

  cut(lineId) {
    const line = this.#lines.get(lineId);
    if (!line) return;
    this.#lines.delete(lineId);
    const now = this.#context.currentTime;
    line.gain.gain.setValueAtTime(1, now);
    line.gain.gain.linearRampToValueAtTime(0, now + FADE);
    for (const source of line.sources) source.stop(now + FADE);
    const ends = [...this.#lines.values()].flatMap((other) => other.pieces.map((p) => p.to));
    this.#nextFrame = Math.max(0, ...ends);
  }

  clear() {
    for (const lineId of [...this.#lines.keys()]) this.cut(lineId);
  }

  /** Seconds heard of each line. A finished line is reported once, at its full length. */
  positions() {
    const { sampleRate, currentTime, outputLatency = 0 } = this.#context;
    const now = (currentTime - outputLatency) * sampleRate;
    return [...this.#lines].map(([lineId, line]) => {
      const finished = line.ended && line.pieces.every((piece) => piece.to <= now);
      if (finished) {
        this.#lines.delete(lineId);
        line.gain.disconnect();
        return { lineId, seconds: line.convert.secondsTaken, finished };
      }
      const heard = line.pieces.map(({ from, to }) => Math.min(Math.max(now - from, 0), to - from));
      return { lineId, seconds: heard.reduce((a, b) => a + b, 0) / sampleRate, finished };
    });
  }
}

/** Turns 16-bit PCM into the device's sample rate.
 *
 * The browser could convert each piece itself, but it would treat every piece as a separate
 * sound and leave faint clicks at the joins. This remembers where the last piece ended. */
class Converter {
  #from;
  #to;
  #taken = 0; // samples in, over all pieces
  #made = 0; // samples out, over all pieces
  #previous = 0; // last sample of the piece before
  #halfSample = null; // a piece may end between a sample's two bytes

  constructor(from, to) {
    this.#from = from;
    this.#to = to;
  }

  get secondsTaken() {
    return this.#taken / this.#from;
  }

  next(pcm) {
    const input = this.#samples(pcm);
    const output = [];
    for (;;) {
      const at = (this.#made * this.#from) / this.#to - this.#taken;
      if (at >= input.length - 1) break;
      const before = Math.floor(at);
      const a = before < 0 ? this.#previous : input[before];
      output.push(a + (input[before + 1] - a) * (at - before));
      this.#made += 1;
    }
    if (input.length) this.#previous = input[input.length - 1];
    this.#taken += input.length;
    return Float32Array.from(output);
  }

  #samples(pcm) {
    let bytes = pcm;
    if (this.#halfSample !== null) {
      bytes = new Uint8Array(pcm.length + 1);
      bytes[0] = this.#halfSample;
      bytes.set(pcm, 1);
    }
    const count = Math.floor(bytes.length / 2);
    this.#halfSample = bytes.length % 2 ? bytes[bytes.length - 1] : null;
    const view = new DataView(bytes.buffer, bytes.byteOffset);
    return Float32Array.from({ length: count }, (_, i) => view.getInt16(i * 2, true) / 32768);
  }
}
