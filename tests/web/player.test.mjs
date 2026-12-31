// Run by test_player.py. A pretend AudioContext records what would be played and when.
import assert from "node:assert/strict";
import { test } from "node:test";
import { SoundPlayer } from "../../src/web/static/player.js";

class PretendContext {
  constructor(sampleRate = 48000) {
    this.sampleRate = sampleRate;
    this.currentTime = 1;
    this.outputLatency = 0;
    this.destination = {};
    this.sources = [];
  }
  createGain() {
    const gain = { setValueAtTime() {}, linearRampToValueAtTime() {} };
    return { gain, connect() {}, disconnect() {} };
  }
  createBuffer(_channels, length, rate) {
    return { length, rate, copyToChannel(samples) { this.samples = samples; } };
  }
  createBufferSource() {
    const source = {
      connect() {},
      start: (when) => { source.when = when; },
      stop: (when) => { source.stopped = when; },
    };
    this.sources.push(source);
    return source;
  }
}

const wave = (count) => Int16Array.from({ length: count }, (_, i) => 8000 * Math.sin(i / 9));
const bytes = (samples) => new Uint8Array(samples.buffer, samples.byteOffset, samples.byteLength);
const near = (a, b, gap = 1e-6) => assert.ok(Math.abs(a - b) <= gap, `${a} is not ${b}`);

function playInPieces(rate, sizes, contextRate) {
  const context = new PretendContext(contextRate);
  const player = new SoundPlayer(context);
  const pcm = bytes(wave(4800));
  player.start(1, rate);
  let from = 0;
  for (const size of [...sizes, pcm.length]) {
    player.add(1, pcm.subarray(from, from + size));
    from += size;
  }
  const played = context.sources.flatMap((s) => [...s.buffer.samples]);
  return { context, player, played };
}

for (const [rate, contextRate] of [[24000, 48000], [22050, 48000], [48000, 48000], [48000, 44100]]) {
  test(`${rate} Hz in pieces sounds the same as whole, on a ${contextRate} Hz device`, () => {
    const whole = playInPieces(rate, [], contextRate).played;
    // Odd sizes split a sample across two messages.
    const { context, played } = playInPieces(rate, [2, 1000, 333, 1, 2222], contextRate);
    assert.deepEqual(played, whole);
    near(whole.length, (4800 * contextRate) / rate, 3);

    const [first, ...rest] = context.sources;
    let end = first.when + first.buffer.length / contextRate;
    for (const source of rest) {
      near(source.when, end, 1e-9);
      end = source.when + source.buffer.length / contextRate;
    }
  });
}

test("position counts sound heard, not gaps or sound still on its way", () => {
  const context = new PretendContext();
  const player = new SoundPlayer(context);
  player.start(1, 24000);
  assert.deepEqual(player.positions(), [{ lineId: 1, seconds: 0, finished: false }]);
  player.add(1, bytes(wave(24000)));
  const begins = context.sources[0].when;
  context.currentTime = begins + 0.5;
  near(player.positions()[0].seconds, 0.5);
  context.outputLatency = 0.2;
  near(player.positions()[0].seconds, 0.3);
  context.outputLatency = 0;

  context.currentTime = begins + 5; // the voice fell behind
  near(player.positions()[0].seconds, 1, 1e-3);
  player.add(1, bytes(wave(24000)));
  context.currentTime = context.sources[1].when + 0.25;
  near(player.positions()[0].seconds, 1.25, 1e-3);

  player.end(1);
  assert.equal(player.positions()[0].finished, false);
  context.currentTime += 1;
  assert.deepEqual(player.positions(), [{ lineId: 1, seconds: 2, finished: true }]);
  assert.deepEqual(player.positions(), []);
});

test("cut silences at once and later sound of that line is ignored", () => {
  const context = new PretendContext();
  const player = new SoundPlayer(context);
  player.start(1, 24000);
  for (let i = 0; i < 5; i++) player.add(1, bytes(wave(24000)));
  context.currentTime += 0.5;
  player.cut(1);
  for (const source of context.sources) assert.ok(source.stopped <= context.currentTime + 0.02);
  player.add(1, bytes(wave(100)));
  assert.equal(context.sources.length, 5);
  assert.deepEqual(player.positions(), []);

  player.start(2, 24000);
  player.add(2, bytes(wave(24000)));
  assert.ok(context.sources[5].when < context.currentTime + 0.2, "next line waits for nothing");
});

test("clear silences every line", () => {
  const context = new PretendContext();
  const player = new SoundPlayer(context);
  for (const id of [1, 2]) {
    player.start(id, 24000);
    player.add(id, bytes(wave(240)));
  }
  player.clear();
  assert.ok(context.sources.every((s) => s.stopped !== undefined));
  assert.deepEqual(player.positions(), []);
});
