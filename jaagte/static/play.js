"use strict";
// Night shift: one watchman, five houses, sixty seconds.
const { again, sound, burst, still, keep } = site;
const $ = id => document.getElementById(id);
const road = $("road"), row = road.querySelector(".row"), man = road.querySelector(".man"), start = $("start"), rule = $("rule");
const SHIFT = 60, LIVES = 3, KNOCKS = 3, KNOCK_EVERY = .6;
const houses = Array.from({ length: 5 }, (_, n) => {
  const node = document.createElement("button");
  node.className = `lot house c${n}`;
  node.type = "button";
  node.innerHTML = `<svg viewBox="0 0 120 152" aria-hidden="true">${house(n)}</svg><span class="pips"><i></i><i></i><i></i></span><b class="fuse"></b>`;
  row.append(node);
  const h = { node, n, kind: null, since: 0, lasts: 0, knocks: 0 };
  node.addEventListener("pointerdown", () => go(h));
  node.addEventListener("click", event => { if (!event.detail) go(h); }); // the keyboard
  return h;
});
let on = false, clock = 0, last = 0, next = 0, score = 0, missed = 0, target = null, knockAt = 0;

function draw(h) {
  h.node.dataset.status = h.kind ? "down" : "up";
  h.node.ariaLabel = `House ${h.n + 1}, ${h.kind ? "dark" : "light on"}`;
  [...h.node.querySelectorAll(".pips i")].forEach((pip, n) => pip.classList.toggle("hit", n < h.knocks));
}
function set(id, value) { $(id).textContent = value; again($(id), "bump"); }
function light(h) { h.kind = null; h.knocks = 0; draw(h); }
function stand(h) {
  const box = h.node.getBoundingClientRect(), to = Math.max(-14, box.left - road.getBoundingClientRect().left - 34 + (box.width - 120) / 2);
  const from = parseFloat(getComputedStyle(man).translate) || 0, seconds = still.matches ? 0 : Math.min(.45, Math.abs(to - from) / 1500);
  man.classList.toggle("left", to < from - 2);
  man.classList.add("walking", "hurry");
  man.style.transition = `translate ${seconds}s linear`;
  man.style.translate = `${to}px 0`;
  setTimeout(() => { if (target === h || !on) man.classList.remove("walking", "hurry", "left"); }, seconds * 1000);
  return seconds;
}
function go(h) {
  if (!on || target === h) return;
  if (target) { target.knocks = 0; draw(target); } // he left, so the count starts again
  target = h;
  knockAt = clock + stand(h) + .05;
}
function knock(h) {
  again(man, "thump");
  sound("knock");
  if (!h.kind) {
    rule.textContent = h.knocks ? "Only a blip. The light came back." : "The light is on here. Let them sleep.";
    target = null;
    h.knocks = 0;
    return draw(h);
  }
  h.knocks++;
  draw(h);
  knockAt = clock + KNOCK_EVERY;
  if (h.knocks < KNOCKS) return;
  if (h.kind === "blip") return light(h);
  target = null;
  set("score", ++score);
  again(man, "call");
  sound("call");
  burst(h.node);
  light(h);
  rule.textContent = "A real outage, and you caught it.";
}
function darken() {
  const free = houses.filter(h => !h.kind && h !== target);
  if (!free.length) return;
  const h = free[Math.floor(Math.random() * free.length)], hard = clock / SHIFT;
  h.kind = Math.random() < .4 ? "blip" : "real";
  h.since = clock;
  h.lasts = h.kind === "blip" ? .7 + Math.random() * .7 : 7 - 2.6 * hard;
  draw(h);
}
function frame(now) {
  if (!on) return;
  clock += Math.min(.1, (now - last) / 1000); // a hidden tab pauses the game
  last = now;
  $("time").textContent = Math.max(0, Math.ceil(SHIFT - clock));
  if (clock >= next) { darken(); next = clock + 2.1 - 1.15 * clock / SHIFT; }
  for (const h of houses) {
    if (!h.kind) continue;
    const left = 1 - (clock - h.since) / h.lasts;
    // The bar looks the same for both kinds, or it would give the answer away.
    h.node.querySelector(".fuse").style.transform = `scaleX(${Math.max(0, h.kind === "blip" ? 1 - (clock - h.since) / 7 : left)})`;
    if (left > 0) continue;
    if (h.kind === "real") {
      if (target === h) target = null;
      set("missed", ++missed);
      sound("bad");
      burst(h.node, "#ff5d5f");
      rule.textContent = "Missed one. Nobody was told.";
      light(h);
    } else { const knocked = h.knocks; light(h); if (target === h) h.knocks = knocked; }
  }
  if (target && clock >= knockAt) knock(target);
  document.documentElement.classList.toggle("alarm", missed === LIVES - 1);
  if (missed >= LIVES || clock >= SHIFT) return finish();
  requestAnimationFrame(frame);
}
function finish() {
  on = false;
  target = null;
  houses.forEach(light);
  const best = Math.max(score, Number(keep.get("best")) || 0), record = score && score > (Number(keep.get("best")) || 0);
  keep.set("best", best);
  document.documentElement.classList.remove("alarm");
  rule.textContent = `${missed >= LIVES ? "Three missed, so the shift is over." : "Morning at last."} You caught ${score}. ${record ? "A new best!" : `Your best is ${best}.`}`;
  if (record) { burst($("score")); sound("good"); }
  start.textContent = "Another shift";
  start.hidden = false;
  start.focus({ preventScroll: true });
}
start.addEventListener("click", () => {
  houses.forEach(light);
  [clock, next, score, missed] = [0, .8, 0, 0];
  $("score").textContent = $("missed").textContent = "0";
  rule.textContent = "Watch the windows.";
  start.hidden = true;
  on = true;
  last = performance.now();
  road.scrollIntoView({ block: "end", behavior: "instant" });
  requestAnimationFrame(frame);
});
houses.forEach(draw);
stand(houses[2]);
