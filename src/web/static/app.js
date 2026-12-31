// Shows what the booth sends and tells it how much this page has played.
// Text from the booth is only ever set with textContent, so it can't become markup.
// The messages are listed at the top of hub.py.

import { SoundPlayer } from "./player.js";

const RETRY_SECONDS = [1, 2, 4, 5];
const REPORT_EVERY = 100; // milliseconds between playback reports
const ALIVE_EVERY = 1000; // the booth stops counting a page it hasn't heard from for 3 s
const RECOVERED_FOR = 8000;
const MAX_LINES = 2000;
const CHART_POINTS = 40;

const PARTS = { feed: "Play feed", writer: "Writer", voice: "Voice" };
const SPEAKERS = { play_by_play: "Play-by-play", colour: "Colour" };
const PRIORITIES = ["Filler (0)", "Minor (1)", "Normal (2)", "Big (3)"];
const SOURCES = {
  model: "Written by AI",
  template: "Ready-made sentence",
  recap: "Recap of a play that could not be called in time",
  correction: "Correction of an earlier call",
};
const STATES = { speaking: "Speaking now", cut: "Cut off", dropped: "Cut off" };

const $ = (id) => document.getElementById(id);

let socket = null;
let connected = false;
let failedTries = 0;
let run = null; // which game the page is showing
let running = false;
let game = null;
let busy = false; // a Start or Stop is on its way
const lines = new Map(); // id -> {line, row}, where row is null until it is spoken
const problems = new Map(); // part -> message
let chosenLine = null;

let context = null;
let player = null;
let wantSound = false;
let soundBlocked = false;
let sound = { on: false, elsewhere: false }; // the booth's view of this page
let lastSent = 0;

// --- Connection -----------------------------------------------------------------------

function connect() {
  socket = new WebSocket(`ws://${location.host}/ws`);
  socket.binaryType = "arraybuffer";
  socket.onmessage = ({ data }) => {
    if (data instanceof ArrayBuffer) {
      player?.add(new DataView(data).getUint32(0, true), new Uint8Array(data, 4));
      return;
    }
    const message = JSON.parse(data);
    handlers[message.type]?.(message);
    // Timers slow down in a hidden tab, but messages don't, so answer them too.
    if (sound.on && performance.now() - lastSent > ALIVE_EVERY / 2) send({ type: "alive" });
  };
  socket.onclose = () => {
    connected = false;
    sound = { on: false, elsewhere: false };
    setText(
      "connection",
      "Not connected to the booth, so this page may be out of date. Trying again…",
    );
    showControls();
    const wait = RETRY_SECONDS[Math.min(failedTries, RETRY_SECONDS.length - 1)];
    failedTries += 1;
    setTimeout(connect, wait * 1000);
  };
}

function send(message) {
  if (socket.readyState !== WebSocket.OPEN) return;
  socket.send(JSON.stringify(message));
  lastSent = performance.now();
}

const handlers = {
  snapshot(message) {
    const returning = !connected && failedTries > 0;
    const wasRunning = running;
    connected = true;
    failedTries = 0;
    setText("connection", "");
    if (returning) {
      const stopped = wasRunning && !message.running;
      setText("action", stopped ? "Connected again, but the game has stopped." : "Connected again.");
      loadGames();
    } else if (message.running) {
      setText("action", "");
    }

    player?.clear();
    if (message.run !== run) clearLines();
    run = message.run;
    running = message.running;
    const kept = new Set(message.lines.map((line) => line.id));
    for (const id of [...lines.keys()]) if (!kept.has(id)) removeLine(id);
    message.lines.forEach(putLine);
    showWhy();
    showExcitement();
    problems.clear();
    for (const status of message.statuses) if (!status.ok) problems.set(status.part, status.message);
    showProblems();
    game = message.game;
    showGame();
    showScore(message.scoreboard);
    showControls();
  },

  ended() {
    running = false;
    setText("action", "The game is over.");
    showGame();
    showControls();
  },

  line(line) {
    putLine(line);
    showWhy();
  },

  line_state({ line_id: id, state }) {
    if (state === "cut" || state === "dropped") player?.cut(id);
    const entry = lines.get(id);
    if (!entry) return;
    if (state === "dropped" && entry.line.state === "queued") removeLine(id);
    else putLine({ ...entry.line, state });
    showWhy();
  },

  excitement({ line_id: id, value }) {
    const entry = lines.get(id);
    if (!entry) return;
    entry.line.excitement = value;
    showExcitement();
    showWhy();
  },

  scoreboard: showScore,

  status({ part, ok, message }) {
    if (ok && problems.delete(part)) showRecovered(`${PARTS[part]}: ${message || "Working again."}`);
    if (!ok) problems.set(part, message);
    showProblems();
  },

  audio_start({ line_id: id, sample_rate: rate }) {
    player?.start(id, rate);
  },

  audio_end({ line_id: id }) {
    player?.end(id);
  },

  sound(message) {
    sound = message;
    if (message.elsewhere) wantSound = false; // don't fight the other tab for it
    if (!message.on) {
      player?.clear();
      askForSound();
    }
    showControls();
  },
};

// --- Sound ----------------------------------------------------------------------------

/** Browsers allow sound only after a click or key press, so call this from one. */
async function turnOnSound() {
  wantSound = true;
  if (!context) {
    context = new AudioContext();
    player = new SoundPlayer(context);
    context.onstatechange = soundAllowanceChanged;
  }
  // When the browser refuses, `resume` may never answer.
  await Promise.race([context.resume().catch(() => {}), pause(1000)]);
  soundAllowanceChanged();
}

function turnOffSound() {
  wantSound = false;
  player?.clear();
  send({ type: "listen", on: false });
}

/** The browser can also take sound away later, such as during a phone call. */
function soundAllowanceChanged() {
  soundBlocked = context.state !== "running";
  if (soundBlocked && sound.on) {
    player.clear();
    send({ type: "listen", on: false });
  }
  askForSound();
  showControls();
}

function askForSound() {
  if (wantSound && !soundBlocked) send({ type: "listen", on: true });
}

function reportPlayback() {
  if (!sound.on) return;
  for (const { lineId, seconds } of player.positions()) {
    send({ type: "position", run, line_id: lineId, seconds });
  }
  if (performance.now() - lastSent >= ALIVE_EVERY) send({ type: "alive" });
}

// --- Game and controls ----------------------------------------------------------------

async function loadGames() {
  const answer = await ask("GET", "/api/games");
  const picker = $("games");
  const before = picker.value;
  if (!answer.ok) {
    picker.replaceChildren(new Option("No games loaded", ""));
    setText("action", answer.body.message);
  } else if (!answer.body.length) {
    picker.replaceChildren(new Option("No games to call right now", ""));
  } else {
    picker.replaceChildren(
      ...answer.body.map((game) => new Option(`${gameName(game)} (${gameState(game)})`, game.id)),
    );
    if (answer.body.some((game) => String(game.id) === before)) picker.value = before;
  }
}

async function startOrStop() {
  if (busy || !connected) return;
  busy = true;
  showControls();
  setText("action", running ? "Stopping…" : "Starting…");
  let answer;
  if (running) {
    answer = await ask("POST", "/api/stop");
  } else if (!$("games").value) {
    answer = { ok: false, body: { message: "Choose a game first." } };
  } else {
    await turnOnSound();
    answer = await ask("POST", "/api/start", { game_id: Number($("games").value) });
  }
  busy = false;
  setText("action", answer.ok ? "" : answer.body.message);
  showControls();
}

async function ask(method, path, body) {
  try {
    const response = await fetch(path, {
      method,
      headers: body && { "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
    });
    return { ok: response.ok, body: await response.json() };
  } catch {
    return { ok: false, body: { message: "The booth did not answer. Is it running?" } };
  }
}

function showControls() {
  // aria-disabled, not disabled, so a keyboard user's place on the button is kept.
  $("start-stop").textContent = running ? "Stop" : "Start";
  $("start-stop").setAttribute("aria-disabled", String(busy || !connected));
  $("games").disabled = running || busy;
  $("sound").textContent = sound.on ? "Turn off sound" : "Turn on sound";

  let hint = "";
  if (running && connected && !sound.on && !busy) {
    if (sound.elsewhere) hint = "Sound is playing in another tab. “Turn on sound” moves it here.";
    else if (soundBlocked) hint = "Your browser is blocking sound. Press “Turn on sound”.";
    else hint = "The game is on, but sound is off here. Press “Turn on sound” to listen.";
  }
  setText("sound-hint", hint);
}

function showGame() {
  $("away-name").textContent = game ? teamName(game.away) : "Away";
  $("home-name").textContent = game ? teamName(game.home) : "Home";
  let text = "";
  if (game) {
    text = `${running ? "Now calling" : "Last game"}: ${gameName(game)}.`;
    if (game.paced_by === "wallclock") {
      text += " Paced from play times, because this game was never recorded live.";
    }
  }
  setText("on-air", text);
}

function showScore(score) {
  $("away-score").textContent = score ? score.away : "–";
  $("home-score").textContent = score ? score.home : "–";
  $("unconfirmed").hidden = !score || score.confirmed;
  setText("game-clock", score ? `${periodName(score.period)}, ${clockText(score.clock)}` : "No score yet.");
}

function showProblems() {
  const texts = [...problems].map(([part, message]) => `${PARTS[part]}: ${message}`);
  const list = $("problems");
  // A part that keeps failing repeats itself. Only a change is worth announcing.
  if (texts.join("\n") === [...list.children].map((item) => item.textContent).join("\n")) return;
  list.replaceChildren(...texts.map((text) => element("li", text)));
}

let recoveredTimer;
function showRecovered(text) {
  setText("recovered", text);
  clearTimeout(recoveredTimer);
  recoveredTimer = setTimeout(() => setText("recovered", ""), RECOVERED_FOR);
}

// --- Transcript -----------------------------------------------------------------------

function putLine(line) {
  const entry = lines.get(line.id) ?? { row: null };
  entry.line = line;
  lines.set(line.id, entry);
  // A line still waiting may be rewritten or dropped, so it isn't part of the transcript yet.
  if (line.state !== "queued") {
    const list = $("transcript");
    const atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 40;
    if (!entry.row) {
      entry.row = newRow(line.id);
      list.append(entry.row);
      if (!chosenLine) makeReachable(entry.row);
    }
    const [speaker, text] = entry.row.children;
    const state = STATES[line.state];
    setText(speaker, SPEAKERS[line.speaker] + (state ? ` · ${state}` : ""));
    setText(text, line.text);
    if (line.state === "speaking") entry.row.setAttribute("aria-current", "true");
    else entry.row.removeAttribute("aria-current");
    if (atEnd) list.scrollTop = list.scrollHeight;
  }
  if (lines.size > MAX_LINES) removeLine(lines.keys().next().value);
  $("transcript-empty").hidden = $("transcript").children.length > 0;
}

function newRow(id) {
  const row = element("li");
  row.dataset.id = id;
  const speaker = element("p");
  speaker.className = "speaker";
  const text = element("p");
  text.id = `line-${id}`;
  const why = element("button", "Why?");
  why.type = "button";
  why.tabIndex = -1;
  why.setAttribute("aria-pressed", "false");
  why.setAttribute("aria-describedby", text.id);
  why.setAttribute("aria-controls", "why");
  row.append(speaker, text, why);
  return row;
}

function removeLine(id) {
  lines.get(id)?.row?.remove();
  lines.delete(id);
  if (chosenLine === id) chooseLine(null);
  $("transcript-empty").hidden = $("transcript").children.length > 0;
}

function clearLines() {
  lines.clear();
  $("transcript").replaceChildren();
  $("transcript-empty").hidden = false;
  chooseLine(null);
}

/** Tab stops once in the transcript, not on hundreds of buttons. Arrow keys do the rest. */
function makeReachable(row) {
  const list = $("transcript");
  const before = list.querySelector('button[tabindex="0"]');
  if (before && before === document.activeElement) return;
  if (before) before.tabIndex = -1;
  if (row) row.lastElementChild.tabIndex = 0;
}

/** Null means follow the latest line. */
function chooseLine(id) {
  $("transcript").querySelector('[aria-pressed="true"]')?.setAttribute("aria-pressed", "false");
  chosenLine = id;
  $("follow").checked = id === null;
  const row = id === null ? $("transcript").lastElementChild : lines.get(id).row;
  if (id !== null) row.lastElementChild.setAttribute("aria-pressed", "true");
  makeReachable(row);
  showWhy();
}

function transcriptClicked(event) {
  const button = event.target.closest("button");
  if (!button) return;
  chooseLine(Number(button.parentElement.dataset.id));
  $("why").scrollIntoView({ block: "nearest" });
}

function transcriptKeyPressed(event) {
  const row = event.target.closest("li");
  if (!row) return;
  const next = {
    ArrowUp: row.previousElementSibling,
    ArrowDown: row.nextElementSibling,
    Home: row.parentElement.firstElementChild,
    End: row.parentElement.lastElementChild,
  }[event.key];
  if (next === undefined) return;
  event.preventDefault();
  if (!next) return;
  next.lastElementChild.focus();
  chooseLine(Number(next.dataset.id));
}

// --- Why it said this, and excitement ---------------------------------------------------

function showWhy() {
  const latest = $("transcript").lastElementChild;
  const id = chosenLine ?? (latest && Number(latest.dataset.id));
  const line = lines.get(id)?.line;
  $("why-empty").hidden = Boolean(line);
  $("why-details").hidden = !line;
  if (!line) return;
  const plays = line.play_keys.map((key) => `number ${key}`).join(", ");
  setText("why-text", line.text);
  setText("why-play", plays ? `Play ${plays}` : "None. This line is not about one play.");
  setText("why-priority", PRIORITIES[line.priority]);
  setText("why-source", SOURCES[line.source]);
  setText("why-check", line.check || "No result given");
  setText("why-facts", line.fact_ids.join(", ") || "None listed");
  setText(
    "why-excitement",
    line.excitement === null ? "Not measured" : `${outOf100(line.excitement)} out of 100`,
  );
}

function showExcitement() {
  const values = [...lines.values()]
    .map(({ line }) => line.excitement)
    .filter((value) => value !== null)
    .slice(-CHART_POINTS);
  const gap = 400 / (CHART_POINTS - 1);
  const points = values.map((value, i) => `${i * gap},${100 - outOf100(value)}`);
  if (points.length === 1) points.push(points[0]);
  $("chart-line").setAttribute("points", points.join(" "));
  setText(
    "excitement",
    values.length
      ? `Latest line: ${outOf100(values.at(-1))} out of 100. The chart shows the last ${CHART_POINTS} lines, oldest on the left.`
      : "Nothing measured yet.",
  );
}

// --- Words and small helpers ------------------------------------------------------------

const teamName = (team) => `${team.city} ${team.name}`;
const gameName = (game) => `${teamName(game.away)} at ${teamName(game.home)}`;
const gameState = (game) => ({ pre: "not started", live: "live", final: "finished" })[game.state];
const outOf100 = (value) => Math.round(Math.min(Math.max(value, 0), 1) * 100);
const pause = (ms) => new Promise((done) => setTimeout(done, ms));

function periodName(period) {
  if (period <= 4) return ["1st", "2nd", "3rd", "4th"][period - 1] + " quarter";
  return period === 5 ? "Overtime" : `Overtime ${period - 4}`;
}

function clockText(clock) {
  if (clock === null) return "time not given";
  if (clock < 60) return `${clock.toFixed(1)} seconds left`;
  const seconds = Math.floor(clock);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")} left`;
}

function element(tag, text = "") {
  const made = document.createElement(tag);
  made.textContent = text;
  return made;
}

/** Leaves unchanged text alone, so screen readers don't repeat it. */
function setText(target, text) {
  const found = typeof target === "string" ? $(target) : target;
  if (found.textContent !== text) found.textContent = text;
}

$("start-stop").addEventListener("click", startOrStop);
$("sound").addEventListener("click", () => (sound.on ? turnOffSound() : turnOnSound()));
$("refresh").addEventListener("click", loadGames);
$("transcript").addEventListener("click", transcriptClicked);
$("transcript").addEventListener("keydown", transcriptKeyPressed);
$("follow").addEventListener("change", (event) => {
  const latest = $("transcript").lastElementChild;
  chooseLine(event.target.checked || !latest ? null : Number(latest.dataset.id));
});
$("read-aloud").addEventListener("change", (event) => {
  $("transcript-log").setAttribute("aria-live", event.target.checked ? "polite" : "off");
});
setInterval(reportPlayback, REPORT_EVERY);
loadGames();
connect();
