"use strict";
const live = document.querySelector("main");
const parts = [...document.querySelectorAll("[data-live]")];
const drawn = new Map(parts.map(part => [part.id, part.innerHTML]));
let asked = 0, applied = 0;

function ago(text) {
  const s = Math.max(0, Math.round((Date.now() - new Date(text)) / 1000));
  return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.floor(s / 60)}m ago` : `${Math.floor(s / 3600)}h ago`;
}
function tick() {
  for (const e of live.querySelectorAll("[data-checked]")) e.textContent = `, checked ${ago(e.dataset.checked)}`;
}

function pick(days, index) {
  const bars = [...days.children], bar = bars[index], readout = days.nextElementSibling;
  bars.forEach(b => b.classList.toggle("picked", b === bar));
  days.classList.toggle("picking", Boolean(bar));
  readout.textContent = bar ? bar.dataset.text : readout.dataset.intro;
  days.ariaValueNow = bar ? index + 1 : 30;
  days.ariaValueText = readout.textContent;
}
function point(event) {
  const days = event.target.closest?.(".days");
  if (!days) return;
  const box = days.getBoundingClientRect();
  const index = Math.floor((event.clientX - box.left) / box.width * 30);
  pick(days, Math.min(29, Math.max(0, index)));
}
live.addEventListener("pointermove", point);
live.addEventListener("pointerdown", point);
live.addEventListener("pointerout", event => {
  const days = event.target.closest(".days");
  if (days && event.pointerType === "mouse" && !days.contains(event.relatedTarget)) pick(days, -1);
});
live.addEventListener("keydown", event => {
  const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, Home: -30, End: 30 }[event.key];
  if (!step || !event.target.matches(".days")) return;
  event.preventDefault();
  pick(event.target, Math.min(29, Math.max(0, Number(event.target.ariaValueNow) - 1 + step)));
});
live.addEventListener("click", event => {
  const site = event.target.closest("summary")?.parentElement;
  if (site) site.classList.toggle("opened", !site.open);
});

// The server draws the page. This swaps in newer drawings of the parts marked data-live,
// without disturbing what the reader has open.
function swap(part, next) {
  if (next.innerHTML === drawn.get(part.id) || part.querySelector(".picking")) return;
  drawn.set(part.id, next.innerHTML);
  const open = [...part.querySelectorAll("details[open]")].map(d => d.dataset.id);
  const focused = part.contains(document.activeElement) ? document.activeElement : null;
  const at = focused?.closest("details")?.dataset.id;
  const kind = ["line", "days", "visit", "stop"].find(name => focused?.classList.contains(name));
  next.querySelectorAll("details").forEach(d => { d.open = open.includes(d.dataset.id); });
  part.replaceChildren(...next.childNodes);
  if (at && kind) part.querySelector(`details[data-id="${at}"] .${kind}`)?.focus({ preventScroll: true });
}
async function refresh() {
  if (document.hidden) return;
  const mine = ++asked;
  try {
    const response = await fetch(location.pathname, { cache: "no-store" });
    if (!response.ok) throw new Error();
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    if (mine < applied) return; // a later answer got here first
    applied = mine;
    parts.forEach(part => swap(part, page.getElementById(part.id)));
    document.body.dataset.mood = page.body.dataset.mood;
    document.title = page.title;
    document.dispatchEvent(new Event("redrawn"));
    document.getElementById("lost").hidden = true;
    tick();
  } catch {
    if (mine < applied) return;
    document.getElementById("lost").hidden = false;
    document.body.dataset.mood = "unsure";
  }
}

tick();
setInterval(tick, 1000);
setInterval(refresh, 5000);
document.addEventListener("visibilitychange", refresh);
