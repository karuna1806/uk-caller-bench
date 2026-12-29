// Everything here happens on the volunteer's own device. Nothing is sent anywhere.

const { cards, questions, wording } = JSON.parse(document.getElementById("data").textContent);
const $ = (id) => document.getElementById(id);
const LONGEST = 20; // seconds

// The link can say which callers to be, for example ?cards=7,8. Otherwise two at random.
const asked = (new URLSearchParams(location.search).get("cards") ?? "").split(",").map(Number)
  .filter((n) => cards.some((c) => c.card === n));
const random = (n) => crypto.getRandomValues(new Uint32Array(1))[0] % n;
while (asked.length < 2) {
  const n = cards[random(cards.length)].card;
  if (!asked.includes(n)) asked.push(n);
}
const BIRDS = ["wren", "robin", "heron", "finch", "swift", "curlew", "plover", "magpie", "kestrel", "puffin"];
const code = `${BIRDS[random(BIRDS.length)]}-${1000 + random(9000)}`;

const steps = asked.flatMap((n) => questions.map((q) => ({ card: cards.find((c) => c.card === n), ...q })));
const clips = new Map();
let at = 0;

// --- The microphone ------------------------------------------------------------------------------

let context, parts, recording = false, timer;

async function openMicrophone() {
  const stream = await navigator.mediaDevices.getUserMedia({
    // The browser must not tidy the sound. A phone network would not either.
    audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false },
  });
  context = new AudioContext();
  const tap = `registerProcessor("tap", class extends AudioWorkletProcessor {
    process([input]) { if (input[0]) this.port.postMessage(input[0].slice()); return true; }
  });`;
  await context.audioWorklet.addModule(URL.createObjectURL(new Blob([tap], { type: "text/javascript" })));
  const node = new AudioWorkletNode(context, "tap");
  context.createMediaStreamSource(stream).connect(node);
  node.port.onmessage = ({ data }) => {
    let loudest = 0;
    for (const x of data) loudest = Math.max(loudest, Math.abs(x));
    const bar = $("level");
    bar.style.width = `${Math.max(loudest * 100, parseFloat(bar.style.width || 0) * 0.9)}%`;
    if (recording) parts.push(data);
  };
}

function wav(chunks, rate) {
  const length = chunks.reduce((n, c) => n + c.length, 0);
  const view = new DataView(new ArrayBuffer(44 + length * 2));
  const text = (at, s) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + length * 2, true); text(8, "WAVEfmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, rate, true); view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, length * 2, true);
  let to = 44;
  for (const chunk of chunks) for (const x of chunk) {
    view.setInt16(to, Math.max(-1, Math.min(1, x)) * 32767, true);
    to += 2;
  }
  return new Uint8Array(view.buffer);
}

// --- One question at a time ------------------------------------------------------------------------

function show() {
  const { card, asks, help } = steps[at];
  $("where").textContent =
    `Caller ${asked.indexOf(card.card) + 1} of ${asked.length}, question ${(at % questions.length) + 1} of ${questions.length}`;
  $("progress").value = at / steps.length;
  $("asked").textContent = asks.startsWith("(") ? asks : `“${asks}”`;
  $("help").textContent = help;
  $("card").replaceChildren(...[["You are", card.name], ["Born", card.born], ["Postcode", card.postcode],
    ["You want", card.slot]].flatMap(([k, v]) => {
    const [dt, dd] = [document.createElement("dt"), document.createElement("dd")];
    dt.textContent = k; dd.textContent = v;
    return [dt, dd];
  }));
  $("note").textContent = "";
  $("play").hidden = $("again").hidden = $("next").hidden = true;
  $("go").hidden = false;
  $("go").textContent = "Record";
  $("asked").focus({ preventScroll: true });
}

function begin() {
  $("play").pause();
  $("play").hidden = $("again").hidden = $("next").hidden = true;
  parts = [];
  recording = true;
  $("go").hidden = false;
  $("go").textContent = "Stop";
  $("note").textContent = "Recording. Say your answer, then press stop.";
  timer = setTimeout(end, LONGEST * 1000);
}

function end() {
  clearTimeout(timer);
  recording = false;
  const { card, key } = steps[at];
  const loudest = Math.max(0, ...parts.map((p) => p.reduce((m, x) => Math.max(m, Math.abs(x)), 0)));
  const seconds = parts.reduce((n, p) => n + p.length, 0) / context.sampleRate;
  $("go").hidden = true;
  $("again").hidden = false;
  if (loudest < 0.02 || seconds < 0.3) {
    $("note").textContent = "We could not hear anything. Move closer to the microphone and record it again.";
    $("again").focus();
    return;
  }
  const sound = wav(parts, context.sampleRate);
  clips.set(`${card.card}-${key}.wav`, sound);
  URL.revokeObjectURL($("play").src);
  $("play").src = URL.createObjectURL(new Blob([sound], { type: "audio/wav" }));
  $("play").hidden = $("next").hidden = false;
  $("note").textContent = loudest > 0.99 ? "That was very loud. Listen back, and move away a little if it crackles." : "";
  $("next").focus();
}

$("go").addEventListener("click", () => (recording ? end() : begin()));
$("again").addEventListener("click", begin);
$("next").addEventListener("click", () => {
  $("play").pause();
  at += 1;
  if (at < steps.length) return show();
  $("booth").hidden = true;
  $("done").hidden = false;
  $("code").textContent = code;
  document.querySelector("#done h1").focus();
});

const about = {};
$("start").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await openMicrophone();
  } catch {
    $("mic").textContent = "The microphone did not start. Allow it for this page in your browser's settings, then try again.";
    return;
  }
  Object.assign(about, {
    code, adult: $("adult").checked, agreed: $("agreed").checked, wording, at: new Date().toISOString(),
    grew_up: $("grew").value, accent: $("accent").value.trim(), device: $("device").value, cards: asked,
  });
  $("consent").hidden = true;
  $("booth").hidden = false;
  scrollTo(0, 0);
  show();
});

// --- One file to save. A plain zip with no compression, so no library is needed -------------------

const TABLE = Uint32Array.from({ length: 256 }, (_, n) => {
  for (let k = 0; k < 8; k++) n = n & 1 ? (n >>> 1) ^ 0xedb88320 : n >>> 1;
  return n;
});
function checksum(bytes) {
  let c = ~0;
  for (const b of bytes) c = TABLE[(c ^ b) & 255] ^ (c >>> 8);
  return ~c >>> 0;
}

function zip(files) {
  const out = [], index = [];
  let offset = 0;
  const put = (list, ...pairs) => {
    const size = pairs.reduce((n, [bytes]) => n + bytes, 0);
    const view = new DataView(new ArrayBuffer(size));
    let to = 0;
    for (const [bytes, value] of pairs) {
      bytes === 4 ? view.setUint32(to, value, true) : view.setUint16(to, value, true);
      to += bytes;
    }
    list.push(new Uint8Array(view.buffer));
    return size;
  };
  for (const [name, bytes] of files) {
    const label = new TextEncoder().encode(name);
    const same = [[2, 0], [2, 0], [2, 0], [2, 33], [4, checksum(bytes)], [4, bytes.length], [4, bytes.length], [2, label.length], [2, 0]];
    const start = offset;
    offset += put(out, [4, 0x04034b50], [2, 20], ...same);
    out.push(label, bytes);
    offset += label.length + bytes.length;
    put(index, [4, 0x02014b50], [2, 20], [2, 20], ...same, [2, 0], [2, 0], [2, 0], [4, 0], [4, start]);
    index.push(label);
  }
  const size = index.reduce((n, b) => n + b.length, 0);
  put(index, [4, 0x06054b50], [2, 0], [2, 0], [2, files.length], [2, files.length], [4, size], [4, offset], [2, 0]);
  return new Blob([...out, ...index], { type: "application/zip" });
}

function everything() {
  const notes = new TextEncoder().encode(JSON.stringify(about, null, 2));
  return zip([["about.json", notes], ...clips]);
}

$("save").addEventListener("click", () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(everything());
  link.download = `${code}.zip`;
  link.click();
});
addEventListener("beforeunload", (e) => { if (clips.size && $("done").hidden) e.preventDefault(); });
