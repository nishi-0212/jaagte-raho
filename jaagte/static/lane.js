"use strict";
// The lane: every website is a house, and the watchman walks past them all.
// #homes holds the facts, drawn by the server. This file only draws and moves things.
const lane = (() => {
  const LOT = 190, LEAST = 6;
  const view = document.getElementById("lane"), strip = view.querySelector(".strip");
  const man = view.querySelector(".man"), dog = view.querySelector(".dog"), caption = document.getElementById("caption");
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const wait = ms => new Promise(done => setTimeout(done, ms));
  const lots = new Map(); // key -> { node, at }
  let turn = 0, width = 0, seen = true, expecting = null, first = true;

  const ROOFS = [
    '<path class="wall" d="M18 62h84v88H18z"/><path class="roof" d="M8 64 60 22l52 42z"/>',
    '<path class="wall" d="M18 46h84v104H18z"/><path class="roof" d="M10 38h100v10H10zM72 18h20v20H72z"/>',
    '<path class="wall" d="M18 62h84v88H18z"/><path class="roof" d="M14 62C16 34 40 26 60 14c20 12 44 20 46 48z"/>',
  ];
  const DOOR = '<path class="door" d="M66 150v-40a11 11 0 0 1 22 0v40z"/>';
  const PANE = '<path class="pane" d="M30 84h24v26H30z"/><path class="bars" d="M42 84v26M30 97h24"/>';
  const TREE = '<path class="trunk" d="M60 150v-52M60 122l14-14"/><path class="leaf" d="M60 34c22 0 34 16 32 34 8 20-10 36-32 36S20 88 28 68c-2-18 10-34 32-34z"/>';
  const LAMP = '<path class="trunk" d="M46 150V44c0-14 24-14 28-2M38 150h16"/><path class="bulb" d="M64 44h20l5 16H59z"/>';
  const PLOT = '<path class="plot" d="M18 62h84v88H18zM18 62l42-36 42 36M60 92v28M46 106h28"/>';

  function draw(key, { kind, name, status }, index) {
    const node = document.createElement(kind === "tree" ? "div" : "button");
    const post = kind === "tree" && index % 2 === 1;
    node.className = `lot ${kind}${kind === "tree" && index % 4 === 2 ? " small-tree" : ""}`;
    node.dataset.key = key;
    node.innerHTML = `<svg viewBox="0 0 120 152" aria-hidden="true">${post ? LAMP : kind === "tree" ? TREE : kind === "plot" ? PLOT : ROOFS[(parseInt(key.split("-")[1]) || 1) % 3] + PANE + DOOR}</svg><span></span>`;
    if (kind !== "tree") node.type = "button";
    node.lastChild.textContent = name;
    if (status) node.dataset.status = status;
    return node;
  }

  // Match the houses to the facts. Houses that stay are moved, never redrawn.
  function sync() {
    const facts = [...document.querySelectorAll("#homes > *")].map(e => [e.dataset.key, e.dataset]);
    const wanted = [["tree-0", { kind: "tree", name: "" }], ...facts];
    for (let n = 1; wanted.length < LEAST || n === 1; n++) wanted.push([`tree-${n}`, { kind: "tree", name: "" }]);
    const keys = new Set(wanted.map(([key]) => key));
    for (const [key, { node }] of lots) if (!keys.has(key)) { node.remove(); lots.delete(key); }
    wanted.forEach(([key, fact], index) => {
      let lot = lots.get(key);
      if (!lot) {
        lot = { node: draw(key, fact, index) };
        lot.node.classList.toggle("new", !first && fact.kind !== "tree");
        lots.set(key, lot);
        strip.append(lot.node);
      }
      lot.at = index * LOT;
      lot.node.style.translate = `${lot.at}px 0`;
      if (fact.status && (key !== "demo" || first)) light(key, fact.status);
    });
    width = wanted.length * LOT;
    strip.style.width = `${width}px`;
    if (first) { place(LOT * .6); }
    first = false;
    if (expecting && lots.get(expecting)?.node.dataset.status !== "unknown") answered(expecting);
  }
  function light(key, status) {
    const node = lots.get(key)?.node;
    if (!node) return;
    node.dataset.status = status;
    const says = { up: "up", down: "down", unknown: "being checked for the first time", stale: "not checked recently" }[status];
    node.setAttribute("aria-label", `${node.textContent}, ${says}`);
  }

  // Walking. The view follows him when the lane is wider than the screen.
  const here = () => parseFloat(getComputedStyle(man).translate) || 0;
  function place(x, ms = 0) {
    const room = view.clientWidth;
    const shift = width <= room ? (room - width) / 2 : Math.min(0, Math.max(room - width, room / 2 - x - 50));
    for (const [node, to] of [[man, x], [strip, shift]]) {
      node.style.transition = ms ? `translate ${ms}ms linear` : "none";
      node.style.translate = `${to}px 0`;
    }
  }
  async function walk(x, speed, mine) {
    const from = here(), ms = still.matches ? 0 : Math.abs(x - from) / speed * 1000;
    if (Math.abs(x - from) > 2) man.classList.toggle("left", x < from);
    man.classList.toggle("walking", ms > 0);
    man.classList.toggle("hurry", speed > 100);
    place(x, ms);
    await wait(ms);
    if (mine !== turn) return false;
    man.classList.remove("walking", "left");
    return true;
  }
  const door = key => (lots.get(key)?.at ?? 0) - 50; // just left of the house, facing it
  function again(node, name) {
    node.classList.remove(name);
    void node.getBoundingClientRect(); // so that the animation starts over
    node.classList.add(name);
  }

  async function patrol(after = 0) {
    const mine = ++turn;
    await wait(after);
    if (still.matches) return;
    for (let forward = true; mine === turn;) {
      const doors = [...lots].filter(([, { node }]) => !node.matches(".tree")).map(([key]) => door(key)).sort((a, b) => a - b);
      if (!seen || document.hidden || !doors.length) { await wait(1000); continue; }
      const x = here(), next = forward ? doors.find(d => d > x + 5) : doors.findLast(d => d < x - 5);
      if (next === undefined) {
        const end = forward ? width - LOT * .9 : 20;
        if (!await walk(end, 62, mine)) return;
        forward = !forward;
        await wait(1200);
        continue;
      }
      if (!await walk(next, 62, mine)) return;
      again(man, "thump");
      await wait(1500);
    }
  }
  async function attend(key) {
    const mine = ++turn;
    await walk(door(key), 330, mine);
  }
  async function visit(key) {
    const node = lots.get(key)?.node;
    if (!node) return;
    view.scrollIntoView({ block: "nearest", behavior: still.matches ? "auto" : "smooth" });
    const name = node.textContent;
    say(`A new house on the lane. He is off to ${name}.`);
    expecting = null;
    await attend(key);
    again(man, "thump");
    expecting = key;
    if (node.dataset.status !== "unknown") answered(key);
    else {
      say(`Knocking at ${name}.`);
      setTimeout(() => { if (expecting === key) { expecting = null; say(`No answer from ${name} yet. He will try again shortly.`); } }, 6000);
    }
    patrol(5000);
  }
  function answered(key) {
    expecting = null;
    const node = lots.get(key)?.node;
    if (!node) return;
    say(node.dataset.status === "up" ? `${node.textContent} answered. The light is on.` : `${node.textContent} is not answering.`);
  }
  function say(text) { caption.textContent = text; }
  function call() { again(man, "call"); again(dog, "bark"); }

  view.addEventListener("click", event => {
    if (event.target.closest(".man")) return call();
    const key = event.target.closest("button.lot")?.dataset.key;
    if (!key) return;
    if (key === "demo") return run("outage");
    if (key === "plot") return document.getElementById("address").focus();
    const row = document.querySelector(`#mine details[data-id="${key.split("-")[1]}"]`);
    if (!key.startsWith("mine") || !row) { location.href = "/status"; return; }
    row.open = true;
    row.scrollIntoView({ block: "center", behavior: still.matches ? "auto" : "smooth" });
  });
  document.addEventListener("redrawn", sync);
  let size = view.clientWidth;
  addEventListener("resize", () => {
    if (view.clientWidth === size) return; // phones resize when the address bar hides
    size = view.clientWidth;
    place(here());
    if (!man.classList.contains("hurry")) patrol(300);
  });
  new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; }).observe(view);
  sync();
  patrol(1200);
  return {
    wait, light, say, call, attend, visit, patrol,
    thump() { again(man, "thump"); },
    night(on) { document.documentElement.classList.toggle("night", on); },
  };
})();
