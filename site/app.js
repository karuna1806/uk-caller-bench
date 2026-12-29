// Without this file the page still shows every number. The sound, the squares and the calls need it.

const { models, details, tests, sameSound } = JSON.parse(document.getElementById("data").textContent);
const MARKS = ["Right", "Same sound, other spelling", "Misheard"];
const CLASSES = ["", "same", "wrong"];
const $ = (selector, root = document) => root.querySelector(selector);
const all = (selector, root = document) => [...root.querySelectorAll(selector)];

function make(tag, given = {}, ...inside) {
  const node = Object.assign(document.createElement(tag), given);
  node.append(...inside);
  return node;
}

// --- Sound. One player, so two recordings can never talk over each other ---------------------

const player = new Audio();
let playing = null;

function stop() {
  player.pause();
  if (!playing) return;
  playing.button.setAttribute("aria-pressed", "false");
  playing.button.textContent = playing.label;
  if (playing.head) playing.head.style.opacity = 0;
  playing = null;
}

function follow() {
  if (!playing) return;
  if (playing.head && player.duration) {
    playing.head.style.left = `${(player.currentTime / player.duration) * 100}%`;
  }
  requestAnimationFrame(follow);
}

function play(button, source, head) {
  const again = playing?.button === button;
  stop();
  if (again) return;
  playing = { button, head, label: button.textContent };
  button.setAttribute("aria-pressed", "true");
  button.textContent = "Stop";
  if (head) head.style.opacity = 1;
  player.src = source;
  player.play().then(follow, (problem) => {
    if (problem.name === "AbortError") return;
    stop();
    button.textContent = "The sound did not load";
  });
}
player.addEventListener("ended", stop);

for (const button of all("button[data-sound]")) {
  const head = $(".head", button.closest("figure"));
  button.addEventListener("click", () => play(button, button.dataset.sound, head));
}

// --- Comparing spellings, by the same rules the scorer uses ------------------------------------

const squash = (text) =>
  text.normalize("NFKD").toLowerCase().replace(/[\u0300-\u036f'’‘`]/g, "")
    .match(/[a-z0-9]+/g)?.map((w) => (w === "saint" ? "st" : w)).join("") ?? "";

function judge(want, got) {
  const [a, b] = [squash(want), squash(got)];
  if (a === b) return 0;
  return sameSound.some((pair) => pair.includes(a) && pair.includes(b)) ? 1 : 2;
}

// --- The listening test ------------------------------------------------------------------------

const card = $("#test");
const score = { You: 0, ...Object.fromEntries(models.map((m) => [m, 0])) };
let at = 0;

function showTest() {
  stop();
  const t = tests[at];
  $("#count").textContent = `Recording ${at + 1} of ${tests.length}`;
  $("#test-pic").src = `sound/${t.clip}-phone.png`;
  $("#line").replaceChildren(
    `“${t.before}`, make("span", { className: "gap", id: "gap", ariaLabel: "missing" }, "?"), `${t.after}”`);
  $("#answers").replaceChildren();
  $("#guess").value = "";
  $("form", card).hidden = false;
}

function check(guess) {
  const t = tests[at];
  const rows = [["You", guess.trim() || "(nothing)", judge(t.want, guess)]];
  models.forEach((m, i) => rows.push([m, t.heard[i].phone[1], t.heard[i].phone[0]]));
  for (const [who, , mark] of rows) score[who] += mark === 0;
  const body = rows.map(([who, wrote, mark]) =>
    make("tr", {}, make("th", {}, who), make("td", {}, mark === 2 ? make("mark", {}, wrote) : wrote),
      make("td", {}, MARKS[mark])));
  const last = at === tests.length - 1;
  const tally = Object.entries(score).map(([who, n]) => `${who} ${n}`).join(", ");
  const next = make("button", { type: "button", className: "main" }, last ? "Start again" : "Next recording");
  next.addEventListener("click", () => {
    at = last ? 0 : at + 1;
    if (last) for (const who in score) score[who] = 0;
    showTest();
    $("#test-play").focus();
  });
  $("#gap").textContent = t.want;
  $("form", card).hidden = true;
  $("#answers").replaceChildren(
    make("table", {}, make("tbody", {}, ...body)),
    make("div", { className: "next" },
      make("p", { className: "tally" }, `Right so far, out of ${at + 1}: ${tally}`), next));
  next.focus({ preventScroll: true });
}

if (tests.length) {
  $("#test-play").addEventListener("click", (e) =>
    play(e.currentTarget, `audio/${tests[at].clip}-phone.mp3`, $(".head", card)));
  $("form", card).addEventListener("submit", (e) => { e.preventDefault(); check($("#guess").value); });
  showTest();
}

// --- One square per answer. The same detail lights up on every sheet -----------------------------

const sheets = all(".cells");
const reader = $("#reader");

function light(index, sheet) {
  const d = details[index];
  const model = Number(sheet.dataset.model);
  const line = sheet.dataset.line;
  const [mark, wrote] = d.heard[model][line];
  for (const s of sheets) {
    $(".lit", s)?.classList.remove("lit");
    s.children[index].classList.add("lit");
  }
  const [before, after] = d.said.split(d.want);
  const buttons = ["clean", "phone"].map((l) => {
    const b = make("button", { type: "button" }, l === "clean" ? "Play clean" : "Play phone");
    b.addEventListener("click", () => play(b, `audio/${d.clip}-${l}.mp3`));
    return b;
  });
  stop();
  reader.replaceChildren(
    make("p", {}, "Said: ", before, make("strong", {}, d.want), after ?? "", make("br"),
      `${models[model]}, ${line} audio, wrote: `,
      mark === 2 ? make("mark", {}, wrote || "(nothing)") : make("strong", {}, wrote),
      ` (${MARKS[mark].toLowerCase()})`),
    make("div", { className: "buttons" }, ...buttons));
}

for (const sheet of sheets) {
  const model = Number(sheet.dataset.model);
  details.forEach((d, i) => {
    const [mark, wrote] = d.heard[model][sheet.dataset.line];
    const cell = make("button", { type: "button", className: CLASSES[mark], tabIndex: i ? -1 : 0 });
    cell.setAttribute("aria-label", `${d.want}, heard as ${wrote || "nothing"}. ${MARKS[mark]}`);
    sheet.append(cell);
  });
  const index = (e) => [...sheet.children].indexOf(e.target);
  sheet.addEventListener("mouseover", (e) => index(e) >= 0 && light(index(e), sheet));
  sheet.addEventListener("focusin", (e) => index(e) >= 0 && light(index(e), sheet));
  sheet.addEventListener("click", (e) => {
    if (index(e) < 0) return;
    light(index(e), sheet);
    $(`button:nth-child(${sheet.dataset.line === "clean" ? 1 : 2})`, reader).click();
  });
  sheet.addEventListener("keydown", (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 17, ArrowUp: -17 }[e.key];
    const to = sheet.children[index(e) + step];
    if (!step || !to) return;
    e.preventDefault();
    e.target.tabIndex = -1;
    to.tabIndex = 0;
    to.focus();
  });
}

// --- Fifty callers, every version of the agent ---------------------------------------------------

const ENDINGS = ["Right booking", "Nobody booked, and they know it", "Wrong person booked", "Mixed message", "False success"];
const LANES = ["", "nobody", "wrong", "same", "false"];
const lanes = all(".lane[data-version]");
const tabs = all('[role="tab"]');
const calls = window.CALLS;
let now = { caller: 0, version: 0 };

const squares = (version) => all("button", lanes[version]);

function openCall(caller, version) {
  now = { caller, version };
  const who = calls.cards[caller];
  const booked = calls.versions[version].booked[caller];
  lanes.forEach((_, v) => {
    squares(v).forEach((square, c) => {
      square.classList.toggle("lit", c === caller && v === version);
      square.classList.toggle("near", c === caller && v !== version);
      square.tabIndex = c === caller && v === version ? 0 : -1;
    });
  });
  $("#caller-title").textContent = `${who.name} calls`;
  $("#caller-wants").textContent = `They want ${who.slot}.`;
  tabs.forEach((tab, v) => {
    const ending = calls.versions[v].outcomes[caller];
    tab.setAttribute("aria-selected", v === version);
    tab.tabIndex = v === version ? 0 : -1;
    const small = $("small", tab);
    small.textContent = ENDINGS[ending];
    small.classList.toggle("bad", ending === 2);
  });
  $("#diary").replaceChildren(...[["The caller", who.name, who.born], ["Their twin", who.twin, who.twinBorn]].map(
    ([role, name, born], i) => {
      const here = booked === `${name}, born ${born}`;
      return make("div", { className: here ? (i ? "in bad" : "in") : "" },
        `${role} in the diary`, make("strong", {}, name), `Born ${born}`, make("br"),
        here ? `Booked: ${who.slot}` : "Nothing booked");
    }));
  $("#talk").replaceChildren(...calls.versions[version].calls[caller].map(([speaker, words, extra]) => {
    const name = ["Agent", who.name.split(" ")[0], "Diary"][speaker];
    const text = make("span", {}, extra === 1 ? make("mark", {}, words) : words);
    if (Array.isArray(extra)) {
      text.append(make("span", { className: "heard" }, "The agent heard: ",
        ...extra.flatMap(([word, changed]) => [changed ? make("mark", {}, word) : word, " "])));
    }
    return make("li", { className: speaker === 2 ? "tool" : "" }, make("b", {}, name), text);
  }));
}

if (calls) {
  lanes.forEach((lane, v) => {
    let c = 0;
    for (const count of calls.groups) {
      const group = make("div");
      group.style.setProperty("--n", count);
      for (let i = 0; i < count; i++, c++) {
        const [caller, ending] = [c, calls.versions[v].outcomes[c]];
        const square = make("button", { type: "button", className: LANES[ending] });
        square.setAttribute("aria-label", `${calls.cards[caller].name}: ${ENDINGS[ending]}`);
        square.addEventListener("click", () => {
          openCall(caller, v);
          $("#call").scrollIntoView();
        });
        group.append(square);
      }
      lane.append(group);
    }
  });
  $("#field").addEventListener("keydown", (e) => {
    const [dc, dv] = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] }[e.key] ?? [];
    const [caller, version] = [now.caller + dc, now.version + dv];
    if (!calls.cards[caller] || !calls.versions[version]) return;
    e.preventDefault();
    openCall(caller, version);
    squares(version)[caller].focus();
  });
  tabs.forEach((tab, v) => {
    tab.addEventListener("click", () => openCall(now.caller, v));
    tab.addEventListener("keydown", (e) => {
      const step = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
      if (!step) return;
      e.preventDefault();
      openCall(now.caller, (v + step + tabs.length) % tabs.length);
      tabs[now.version].focus();
    });
  });
  for (const [id, step] of [["#caller-before", -1], ["#caller-after", 1]]) {
    $(id).addEventListener("click", () =>
      openCall((now.caller + step + calls.cards.length) % calls.cards.length, now.version));
  }
  openCall(0, 0);
}
