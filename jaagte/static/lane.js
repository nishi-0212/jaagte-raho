"use strict";
// The lane: every website is a house. Jaggu and Raghu walk it by night, like the two real
// workers, and only one of them calls out. By day they sleep, and Moti the dog takes over.
// #homes holds the facts, drawn by the server. This file only draws and moves things.
const lane = (() => {
  const LOT = 190, LEAST = 6;
  const view = document.getElementById("lane"), strip = view.querySelector(".strip");
  const dog = view.querySelector(".dog"), caption = document.getElementById("caption");
  const { still, wait, again, sound, burst } = site;
  const lots = new Map(); // key -> { node, at }
  let width = 0, seen = true, expecting = null, first = true, busy = false;

  const TREE = '<path class="trunk" d="M60 150v-52M60 122l14-14"/><path class="leaf" d="M60 34c22 0 34 16 32 34 8 20-10 36-32 36S20 88 28 68c-2-18 10-34 32-34z"/>';
  const LAMP = '<path class="trunk" d="M46 150V44c0-14 24-14 28-2M38 150h16"/><path class="bulb" d="M64 44h20l5 16H59z"/>';
  const PLOT = '<path class="plot" d="M18 62h84v88H18zM18 62l42-36 42 36M60 92v28M46 106h28"/>';

  function draw(key, { kind, name, status }, index) {
    const node = document.createElement(kind === "tree" ? "div" : "button");
    const post = kind === "tree" && index % 2 === 1;
    node.className = `lot ${kind} c${(parseInt(key.split("-")[1]) || 0) % 5}${kind === "tree" && index % 4 === 2 ? " small-tree" : ""}`;
    node.dataset.key = key;
    node.innerHTML = `<svg viewBox="0 0 120 152" aria-hidden="true">${post ? LAMP : kind === "tree" ? TREE : kind === "plot" ? PLOT : house(parseInt(key.split("-")[1]) || 1)}</svg><span></span>`;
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
    first = false;
    raghu.chair.style.left = `${width - 114}px`;
    if (expecting && lots.get(expecting)?.node.dataset.status !== "unknown") answered(expecting);
  }
  function light(key, status) {
    const node = lots.get(key)?.node;
    if (!node) return;
    node.dataset.status = status;
    const says = { up: "up", down: "down", unknown: "being checked for the first time", stale: "not checked recently" }[status];
    node.setAttribute("aria-label", `${node.textContent}, ${says}`);
  }

  // Walking. Everyone has a place on the strip, and the view follows whoever has the lead
  // when the lane is wider than the screen.
  const isDay = () => document.documentElement.dataset.theme === "day";
  const door = key => (lots.get(key)?.at ?? 0) - 50; // just left of the house, facing it
  let star = null;

  function look(x, ms = 0) {
    const room = view.clientWidth;
    const shift = width <= room ? (room - width) / 2 : Math.min(0, Math.max(room - width, room / 2 - x - 50));
    strip.style.transition = ms ? `translate ${ms}ms linear` : "none";
    strip.style.translate = `${shift}px 0`;
  }
  class Walker {
    constructor(name, node, chair) {
      Object.assign(this, { name, node, chair, turn: 0, resting: false, call: node.querySelector(".shout").textContent });
    }
    get x() { return parseFloat(getComputedStyle(this.node).translate) || 0; }
    get home() { return this.chair ? this.chair.offsetLeft : 108; } // where he sleeps
    get range() {
      const half = width / 2, narrow = width > view.clientWidth * 1.6; // on a phone, keep both in sight
      if (this === moti) return [100, width - 230];
      return this === jaggu || narrow ? [100, half - 60] : [half + 20, width - 230];
    }
    place(x, ms = 0) {
      this.node.style.transition = ms ? `translate ${ms}ms linear` : "none";
      this.node.style.translate = `${x}px 0`;
      if (this === star) look(x, ms);
    }
    async walk(x, speed, mine) {
      const from = this.x, ms = still.matches ? 0 : Math.abs(x - from) / speed * 1000, has = this.node.classList;
      if (Math.abs(x - from) > 2) has.toggle("left", x < from);
      has.toggle("walking", ms > 0);
      has.toggle("hurry", speed > 100);
      this.place(x, ms);
      await wait(ms);
      if (mine !== this.turn) return false;
      has.remove("walking", "left");
      return true;
    }
    rest(on) {
      this.resting = on;
      this.node.hidden = on;
      if (this.chair) {
        this.chair.classList.toggle("empty", !on);
        this.chair.tabIndex = on ? 0 : -1;
      } else dog.toggleAttribute("hidden", !on);
      if (on) this.node.classList.remove("walking", "hurry", "left", "call");
      else this.place(this.home);
    }
    // Do his round, or go to bed, whichever the hour asks for.
    async roam(after = 0) {
      const mine = ++this.turn;
      await wait(after);
      if (mine !== this.turn) return;
      if (isDay() === (this !== moti)) {
        if (!this.resting) {
          if (!await this.walk(this.home, 170, mine)) return;
          this.rest(true);
        }
        return;
      }
      if (this.resting) {
        this.rest(false);
        this.thump();
        await wait(700);
      }
      if (still.matches) return;
      for (let forward = this !== raghu; mine === this.turn;) {
        if (!seen || document.hidden) { await wait(1000); continue; }
        const [low, high] = this.range, x = this.x;
        const doors = [...lots].filter(([, { node }]) => !node.matches(".tree")).map(([key]) => door(key));
        const stops = [low, ...doors.filter(d => d > low && d < high), high].sort((a, b) => a - b);
        const next = forward ? stops.find(d => d > x + 5) : stops.findLast(d => d < x - 5);
        if (next === undefined) { forward = !forward; await wait(900); continue; }
        if (!await this.walk(next, this === moti ? 95 : 62, mine)) return;
        again(this.node, "thump");
        await wait(1500);
      }
    }
    bubble(text) {
      this.node.querySelector(".shout").textContent = text;
      again(this.node, "call");
    }
    thump() { again(this.node, "thump"); sound(this === moti ? "bark" : "knock"); }
    shout() {
      this.bubble(this.call);
      sound(this === moti ? "bark" : "call");
      if (this !== moti) again(dog, "bark");
    }
  }
  const people = name => [name, view.querySelector(`.walker.${name.toLowerCase()}`), view.querySelector(`.nap.${name.toLowerCase()}`)];
  const jaggu = new Walker(...people("Jaggu")), raghu = new Walker(...people("Raghu"));
  const moti = new Walker("Moti", view.querySelector(".scout"), null);
  const everyone = [jaggu, raghu, moti];
  const crew = () => isDay() ? [moti] : [jaggu, raghu];
  let lead = jaggu;

  function follow(walker) {
    lead = star = walker;
    look(walker.x, 500);
  }
  function patrol(after = 0) {
    busy = false;
    star = lead = crew()[0];
    everyone.forEach(w => w.roam(after));
  }
  // Send someone to a house. For an outage both watchmen run, but the first one there
  // has claimed it, and the other goes back without a word to the owner.
  async function attend(key, all = true) {
    busy = true;
    const goal = w => w === raghu ? door(key) + 190 : door(key);
    const near = crew().sort((a, b) => Math.abs(a.x - goal(a)) - Math.abs(b.x - goal(b)));
    near.forEach(w => { if (w.resting) w.rest(false); });
    follow(near[0]);
    const go = w => {
      const mine = ++w.turn;
      return w.walk(goal(w), 330, mine).then(ok => {
        if (ok && w === raghu) w.node.classList.add("left"); // face the house
        return ok && mine === w.turn;
      });
    };
    if (all && near[1]) {
      go(near[1]).then(async ok => {
        if (!ok) return;
        await wait(500);
        near[1].bubble("Yours!");
        near[1].roam(1500);
      });
    }
    await go(near[0]);
  }
  async function visit(key) {
    const node = lots.get(key)?.node;
    if (!node) return;
    view.scrollIntoView({ block: "nearest", behavior: still.matches ? "auto" : "smooth" });
    const name = node.textContent;
    expecting = null;
    const going = attend(key, false);
    say(`A new house on the lane. ${lead.name} is off to ${name}.`);
    await going;
    lead.thump();
    expecting = key;
    if (node.dataset.status !== "unknown") answered(key);
    else {
      say(`${lead.name} is ${lead === moti ? "sniffing around" : "knocking at"} ${name}.`);
      setTimeout(() => { if (expecting === key) { expecting = null; say(`No answer from ${name} yet. We will try again shortly.`); } }, 6000);
    }
    patrol(5000);
  }
  function answered(key) {
    expecting = null;
    const node = lots.get(key)?.node;
    if (!node) return;
    if (node.dataset.status === "up") { burst(node); sound("good"); }
    say(node.dataset.status === "up" ? `${node.textContent} answered. The light is on.` : `${node.textContent} is not answering.`);
  }
  function say(text) { caption.textContent = text; }

  view.addEventListener("click", event => {
    const chair = event.target.closest(".nap");
    if (chair) return again(chair, "call");
    const walker = everyone.find(w => w.node.contains(event.target));
    if (walker) return walker.shout();
    if (event.target.closest(".dog")) { again(dog, "bark"); return sound("bark"); }
    const key = event.target.closest("button.lot")?.dataset.key;
    if (!key) return;
    if (key === "demo") return run("outage");
    if (key === "plot") return document.getElementById("address").focus();
    const row = key.startsWith("mine") && document.querySelector(`#mine details[data-id="${key.split("-")[1]}"]`);
    if (!row) {
      const url = document.querySelector(`#homes [data-key="${key}"]`)?.dataset.url;
      if (url) open(url, "_blank", "noopener");
      return;
    }
    row.open = true;
    row.scrollIntoView({ block: "center", behavior: still.matches ? "auto" : "smooth" });
  });
  document.addEventListener("redrawn", sync);
  const shift = () => say(isDay() ? "Jaggu and Raghu are asleep. Moti has the day shift." : "Jaggu and Raghu are back on the lane. All quiet.");
  document.addEventListener("theme", () => {
    if (busy) return; // the change of shift waits until the trouble is over
    patrol();
    shift();
  });
  let size = view.clientWidth;
  addEventListener("resize", () => {
    if (view.clientWidth === size) return; // phones resize when the address bar hides
    size = view.clientWidth;
    look(star.x);
    if (!busy) patrol(300);
  });
  new IntersectionObserver(([entry]) => { seen = entry.isIntersecting; }).observe(view);
  sync();
  view.querySelectorAll(".nap").forEach(chair => { chair.hidden = false; });
  star = crew()[0];
  jaggu.rest(isDay());
  raghu.rest(isDay());
  moti.rest(!isDay());
  if (isDay()) shift();
  else { jaggu.place(100); raghu.place(raghu.range[1]); }
  patrol(1200);
  return {
    wait, light, say, attend, visit, patrol,
    thump() { lead.thump(); },
    call() { lead.shout(); },
    crew: () => isDay() ? "Moti is" : "Jaggu and Raghu are",
    summary: () => `${lead.name} ${lead === moti ? "barked" : "called out"} twice: once when it went down, once when it came back.`,
    cheer(key) { burst(lots.get(key)?.node); },
    night(on) { document.documentElement.classList.toggle("alarm", on); },
  };
})();
