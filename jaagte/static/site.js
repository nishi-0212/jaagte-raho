"use strict";
// Runs before the page is drawn: the chosen theme, sounds, and small effects shared by all pages.
const site = (() => {
  const root = document.documentElement;
  const keep = { get(k) { try { return localStorage.getItem(k); } catch { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch { /* private window */ } } };
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  root.dataset.theme = keep.get("theme") === "day" ? "day" : "night";
  let loud = keep.get("sound") === "on", audio = null;

  function tone(from, to, start, length, type = "sine", volume = .12) {
    const t = audio.currentTime + start, osc = audio.createOscillator(), gain = audio.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(from, t);
    osc.frequency.exponentialRampToValueAtTime(to, t + length);
    gain.gain.setValueAtTime(volume, t);
    gain.gain.exponentialRampToValueAtTime(.001, t + length);
    osc.connect(gain).connect(audio.destination);
    osc.start(t);
    osc.stop(t + length);
  }
  const SOUNDS = {
    knock() { tone(210, 70, 0, .1, "triangle", .5); tone(210, 70, .22, .1, "triangle", .5); },
    tap() { tone(230, 75, 0, .09, "triangle", .5); },
    thunder() { tone(90, 30, 0, 1.1, "sawtooth", .12); tone(70, 28, .12, 1.3, "square", .05); },
    call() { for (let n = 0; n < 9; n++) tone(n % 2 ? 2250 : 2500, 2350, n * .055, .06, "sine", .1); },
    good() { [523, 659, 784].forEach((f, n) => tone(f, f, n * .09, .3)); },
    bad() { tone(300, 110, 0, .4, "sawtooth", .06); },
    bark() { tone(420, 180, 0, .12, "square", .06); tone(460, 190, .2, .14, "square", .06); },
  };
  function sound(name) {
    if (!loud) return;
    audio ??= new AudioContext();
    if (audio.state === "suspended") audio.resume().catch(() => {});
    if (audio.state === "running" || name === "good") SOUNDS[name]();
  }
  function burst(node, color) {
    if (still.matches || !node) return;
    const box = node.getBoundingClientRect(), x = box.left + box.width / 2 + scrollX, y = box.top + box.height / 2 + scrollY;
    for (let n = 0; n < 22; n++) {
      const bit = document.body.appendChild(document.createElement("i"));
      bit.className = "spark";
      if (color) bit.style.background = color;
      const angle = Math.PI * 2 * n / 22, far = 50 + Math.random() * 90;
      bit.style.left = `${x}px`;
      bit.style.top = `${y}px`;
      bit.animate([{ transform: "none", opacity: 1 }, { transform: `translate(${Math.cos(angle) * far}px, ${Math.sin(angle) * far - 40}px) scale(.2)`, opacity: 0 }], { duration: 700 + Math.random() * 500, easing: "cubic-bezier(.1, .8, .3, 1)" }).finished.then(() => bit.remove());
    }
  }
  function again(node, name) {
    node.classList.remove(name);
    void node.getBoundingClientRect(); // so that the animation starts over
    node.classList.add(name);
  }

  document.addEventListener("DOMContentLoaded", () => {
    const theme = document.getElementById("theme"), noise = document.getElementById("sound");
    theme?.addEventListener("click", () => {
      root.dataset.theme = root.dataset.theme === "day" ? "night" : "day";
      keep.set("theme", root.dataset.theme);
      document.dispatchEvent(new Event("theme"));
    });
    if (noise) {
      noise.ariaPressed = String(loud);
      noise.addEventListener("click", () => {
        loud = !loud;
        keep.set("sound", loud ? "on" : "off");
        noise.ariaPressed = String(loud);
        sound("good");
      });
    }
    if (!still.matches) {
      const watcher = new IntersectionObserver(entries => entries.forEach(entry => {
        if (!entry.isIntersecting) return;
        entry.target.classList.remove("wait");
        watcher.unobserve(entry.target);
      }), { threshold: .15 });
      document.querySelectorAll(".rise").forEach(node => { node.classList.add("wait"); watcher.observe(node); });
      // The scenery shifts and the sky lights up around the pointer.
      const scene = document.querySelector(".scene");
      let due = false;
      scene?.addEventListener("pointermove", event => {
        if (due || event.pointerType !== "mouse") return;
        due = true;
        requestAnimationFrame(() => {
          due = false;
          const box = scene.getBoundingClientRect();
          scene.style.setProperty("--px", ((event.clientX / innerWidth - .5) * 2).toFixed(3));
          scene.style.setProperty("--mx", `${event.clientX}px`);
          scene.style.setProperty("--my", `${event.clientY - box.top}px`);
        });
      });
    }
  });
  return { sound, burst, again, keep, still, wait: ms => new Promise(done => setTimeout(done, ms)) };
})();
