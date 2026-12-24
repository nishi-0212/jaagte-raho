"use strict";
// Night shift. The same rule the app lives by: three misses make an outage, and a blip is
// not worth waking anyone for. All times are in seconds of play, so a hidden tab pauses it.
const { again, sound, burst, still, keep } = site;
const $ = id => document.getElementById(id);
const game = $("game"), road = $("road"), man = road.querySelector(".man"), moti = $("moti"), chai = $("chai");
const KNOCKS = 3, LIVES = 3, NIGHT = 24, BONES = 4;
const NEWS = [
  ["Night 1", "Three knocks on every dark house."],
  ["Night 2: blips", "Some lights come back by themselves. Leave a moment between knocks."],
  ["Night 3: hot chai", "Grab the glass when it appears, and run."],
  ["Night 4: storm", "Lightning can take out several houses at once."],
  ["Night 5: rush", "Everything at once. Good luck."],
];
const RANKS = [[0, "Fast asleep"], [800, "New on the job"], [3000, "Light sleeper"], [8000, "Trusted chowkidar"], [20000, "Head watchman"], [40000, "Legend of the lane"]];

let on = false, clock = 0, last = 0, night = 0, nightEnds = 0, next = 0, storms = [], chaiAt = 0, chaiEnds = 0, fastUntil = 0;
let score = 0, lives = 0, streak = 0, longest = 0, caught = 0, falses = 0, bones = 0, dogBusy = false;
let target = null, queue = 0, arriveAt = 0, nextKnock = 0;

const houses = Array.from({ length: 5 }, (_, n) => {
  const node = document.createElement("button");
  node.className = `lot house c${n}`;
  node.type = "button";
  node.innerHTML = `<svg viewBox="0 0 120 152" aria-hidden="true">${house(n)}</svg><b class="help" aria-hidden="true">!</b><span class="pips"><i></i><i></i><i></i></span><b class="fuse"></b>`;
  $("row").append(node);
  const h = { node, n, fuse: node.querySelector(".fuse"), kind: null, since: 0, lasts: 0, life: 0, knocks: 0, quietUntil: 0 };
  node.addEventListener("pointerdown", () => tap(h));
  node.addEventListener("click", event => { if (!event.detail) tap(h); }); // the keyboard
  return h;
});

// ---- drawing
function draw(h) {
  h.node.dataset.status = h.kind ? "down" : "up";
  h.node.ariaLabel = `House ${h.n + 1}, ${h.kind ? `dark, ${h.knocks} knocks` : "light on"}`;
  [...h.node.querySelectorAll(".pips i")].forEach((pip, n) => pip.classList.toggle("hit", n < h.knocks));
}
const middle = h => { const a = h.node.getBoundingClientRect(); return a.left + a.width / 2 - road.getBoundingClientRect().left; };
function float(h, text, kind = "") {
  const note = Object.assign(document.createElement("div"), { className: `float ${kind}`, textContent: text });
  road.append(note);
  const half = note.offsetWidth / 2 + 8;
  note.style.left = `${Math.min(road.clientWidth - half, Math.max(half, middle(h)))}px`;
  const moves = still.matches ? [{ opacity: 1 }, { opacity: 1 }] : [{ opacity: 0, transform: "translateY(24px) scale(.6)" }, { opacity: 1, transform: "none", offset: .2 }, { opacity: 1, transform: "translateY(-10px)", offset: .75 }, { opacity: 0, transform: "translateY(-44px)" }];
  note.animate(moves, { duration: 1300 }).finished.then(() => note.remove());
}
function hud() {
  const times = multiplier();
  if ($("score").textContent !== String(score)) { $("score").textContent = score; again($("score"), "bump"); }
  $("times").textContent = times > 1 ? `×${times}` : "";
  [...$("lives").children].forEach((lamp, n) => lamp.classList.toggle("gone", n >= lives));
  $("lives").ariaLabel = `${lives} of ${LIVES} lanterns left`;
  [...$("bones").children].forEach((bone, n) => bone.classList.toggle("hit", n < bones));
  const ready = bones >= BONES && !dogBusy;
  moti.classList.toggle("ready", ready);
  moti.ariaLabel = ready ? "Send Moti the dog to catch an outage" : `Moti the dog, ready after ${BONES - bones} more catches`;
  document.documentElement.classList.toggle("alarm", on && lives === 1);
}
const multiplier = () => Math.min(5, 1 + Math.floor(streak / 3));
function announce([title, text]) {
  $("banner").replaceChildren(title, Object.assign(document.createElement("small"), { textContent: text }));
  again($("banner"), "show");
  if (still.matches) { $("banner").style.opacity = 1; setTimeout(() => { $("banner").style.opacity = ""; }, 2800); }
}

// ---- the watchman
function walk(h) {
  const to = middle(h) - (road.clientWidth < 720 ? 74 : 124), from = parseFloat(getComputedStyle(man).translate) || 0;
  const seconds = Math.abs(to - from) / road.clientWidth * (clock < fastUntil ? .35 : 1.05);
  man.classList.toggle("left", to < from - 2);
  man.classList.add("walking", "hurry");
  man.style.transition = still.matches ? "none" : `translate ${seconds}s linear`;
  man.style.translate = `${Math.max(-8, to)}px 0`;
  setTimeout(() => { if (target === h || !on) man.classList.remove("walking", "hurry", "left"); }, seconds * 1000);
  return seconds;
}
function tap(h) {
  if (!on) return;
  if (target !== h) {
    if (target?.knocks) { target.knocks = 0; draw(target); } // he left, so the count starts again
    target = h;
    queue = 0;
    arriveAt = clock + walk(h);
  }
  queue = Math.min(KNOCKS, queue + 1);
}
function knock(h) {
  again(man, "thump");
  sound("tap");
  if (!h.kind) {
    queue = 0;
    if (clock > h.quietUntil) float(h, "The light is on");
    return;
  }
  h.knocks++;
  draw(h);
  if (h.knocks < KNOCKS) return;
  queue = 0;
  if (h.kind === "real") return save(h);
  falses++;
  streak = 0;
  score = Math.max(0, score - 50);
  float(h, "Only a blip! Too hasty", "oops");
  again(road, "shake");
  sound("bad");
  light(h);
  hud();
}
function save(h, byDog = false) {
  const left = Math.max(0, 1 - (clock - h.since) / h.life);
  caught++;
  streak++;
  longest = Math.max(longest, streak);
  const points = (100 + Math.round(left * 10) * 10) * multiplier();
  score += points;
  if (!byDog) { bones = Math.min(BONES, bones + 1); again(man, "call"); sound("call"); }
  float(h, `+${points}`, "win");
  burst(h.node.querySelector("svg"));
  light(h);
  hud();
}
function light(h) {
  h.kind = null;
  h.knocks = 0;
  h.quietUntil = clock + .8;
  if (target === h) queue = 0;
  draw(h);
}

// ---- trouble
function darken(blips) {
  const free = houses.filter(h => !h.kind && clock > h.quietUntil);
  if (!free.length) return;
  const h = free[Math.floor(Math.random() * free.length)];
  h.kind = Math.random() < blips ? "blip" : "real";
  h.since = clock;
  h.life = Math.max(3.8, 8.4 - .75 * night);
  h.lasts = h.kind === "blip" ? .9 + Math.random() * .9 : h.life;
  draw(h);
}
function miss(h) {
  lives--;
  streak = 0;
  float(h, "Missed!", "oops");
  burst(h.node.querySelector("svg"), "#ff5d5f");
  again(road, "shake");
  sound("bad");
  light(h);
  hud();
}
function strike() {
  again(document.querySelector(".flash"), "go");
  sound("thunder");
  again(road, "shake");
  for (let n = 0; n < 3; n++) darken(.65);
}
function dusk() {
  night++;
  nightEnds = clock + NIGHT;
  next = clock + 2.2;
  if (night > 1 && lives < LIVES) lives++;
  storms = night >= 4 ? [clock + 6, clock + 15] : [];
  chaiAt = night >= 3 ? clock + 4 + Math.random() * 5 : Infinity;
  game.classList.toggle("storm", night >= 4);
  $("night").textContent = `Night ${night}`;
  announce(NEWS[night - 1] ?? [`Night ${night}`, "Faster still."]);
  if (night > 1) sound("good");
  hud();
}

// ---- helpers: chai and the dog
function offerChai() {
  chaiAt = Infinity;
  chaiEnds = clock + 5;
  chai.style.left = `${15 + Math.random() * 70}%`;
  chai.hidden = false;
}
function drink() {
  if (!on || chai.hidden) return;
  chai.hidden = true;
  fastUntil = clock + 8;
  game.classList.add("fast");
  burst(man);
  sound("good");
  announce(["Chai!", "Running fast for eight seconds."]);
}
function send() {
  if (!on || dogBusy || bones < BONES) return;
  const h = houses.filter(x => x.kind === "real").sort((a, b) => a.since + a.life - b.since - b.life)[0];
  if (!h) return announce(["Moti sniffs the air", "No real outage right now."]);
  dogBusy = true;
  bones = 0;
  hud();
  sound("bark");
  if (target === h) queue = 0;
  h.since = clock; // he is on his way, so it cannot be missed now
  const go = `translate(${middle(h) - 46}px, -56px)`, time = still.matches ? 1 : 450;
  moti.classList.add("away");
  moti.animate([{ transform: "none" }, { transform: go }], { duration: time, fill: "forwards" }).finished.then(async run => {
    if (on && h.kind === "real") { float(h, "Woof!"); save(h, true); }
    moti.classList.add("home");
    const back = moti.animate([{ transform: go }, { transform: "none" }], { duration: time * 2 });
    run.cancel();
    await back.finished;
    moti.classList.remove("away", "home");
    dogBusy = false;
    hud();
  });
}
const press = (node, action) => {
  node.addEventListener("pointerdown", action);
  node.addEventListener("click", event => { if (!event.detail) action(); });
};
press(moti, send);
press(chai, drink);
addEventListener("keydown", event => {
  if (!on || event.repeat || event.ctrlKey || event.metaKey || event.altKey) return;
  const h = houses[Number(event.key) - 1];
  if (h) tap(h);
  else if (event.key === "d") send();
  else if (event.key === "c") drink();
});

// ---- one frame
function frame(now) {
  if (!on) return;
  clock += Math.min(.1, (now - last) / 1000);
  last = now;
  if (clock >= nightEnds && !houses.some(h => h.kind)) dusk();
  else if (clock >= next && clock < nightEnds) {
    darken(night === 1 ? 0 : .45);
    next = clock + Math.max(.62, 2.25 - .27 * night) * (.75 + Math.random() * .5);
  }
  if (clock >= storms[0] && clock < nightEnds) { storms.shift(); strike(); }
  if (clock >= chaiAt) offerChai();
  if (!chai.hidden && clock >= chaiEnds) chai.hidden = true;
  if (clock >= fastUntil) game.classList.remove("fast");
  $("track").style.transform = `scaleX(${Math.min(1, 1 - (nightEnds - clock) / NIGHT)})`;
  // Knocks come first: one that lands in the last instant counts.
  if (target && queue && clock >= arriveAt && clock >= nextKnock) { queue--; nextKnock = clock + .16; knock(target); }
  for (const h of houses) {
    if (!h.kind) continue;
    const age = clock - h.since;
    h.fuse.style.transform = `scaleX(${Math.max(0, 1 - age / h.life)})`; // the same for both kinds, so it gives nothing away
    if (age < h.lasts) continue;
    if (h.kind === "real") { miss(h); if (!lives) return finish(); continue; }
    if (h.knocks) { score += 25; float(h, "Just a blip. +25"); hud(); }
    light(h);
  }
  requestAnimationFrame(frame);
}
function finish() {
  on = false;
  target = null;
  chai.hidden = true;
  houses.forEach(light);
  game.classList.remove("storm", "fast");
  const old = Number(keep.get("best-shift")) || 0, record = score > old;
  if (record) keep.set("best-shift", score);
  $("title").textContent = `You reached night ${night}`;
  $("rank").textContent = RANKS.findLast(([least]) => score >= least)[1];
  $("final").textContent = score;
  $("best").textContent = record ? "Your best shift yet!" : `Your best is ${old}`;
  $("caught").textContent = caught;
  $("longest").textContent = longest;
  $("falses").textContent = falses;
  $("intro").hidden = true;
  $("outcome").hidden = false;
  $("start").textContent = "Another shift";
  $("hud").hidden = true;
  hud();
  setTimeout(() => { // a moment, so that a late tap does not start the next shift
    $("card").hidden = false;
    $("start").focus({ preventScroll: true });
    if (record) { burst($("final")); sound("good"); }
  }, 900);
}
$("start").addEventListener("click", () => {
  [clock, night, score, streak, longest, caught, falses, bones, fastUntil, nextKnock] = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0];
  lives = LIVES;
  target = null;
  houses.forEach(light);
  $("card").hidden = true;
  $("hud").hidden = false;
  on = true;
  last = performance.now();
  dusk();
  requestAnimationFrame(frame);
});
houses.forEach(draw);
hud();
walk(houses[2]);
