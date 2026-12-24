"use strict";
// Watching a site.
const form = document.getElementById("add");
if (form) {
  const field = form.querySelector("input"), problem = form.querySelector(".problem");
  const ask = async (method, path, body) => {
    let response;
    try {
      response = await fetch(path, { method, headers: body && { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
    } catch {
      throw new Error("Could not reach the server. Please try again.");
    }
    if (response.ok) return response.status === 204 ? null : response.json();
    const { detail } = await response.json().catch(() => ({}));
    throw new Error(typeof detail === "string" ? detail : "That does not look like a website address.");
  };
  let busy = false;
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (busy) return;
    busy = true;
    problem.textContent = "";
    try {
      const { id } = await ask("POST", "/watch", { url: field.value });
      field.value = "";
      await refresh();
      lane.visit(`mine-${id}`);
      for (const seconds of [1, 2, 4]) setTimeout(refresh, seconds * 1000); // see its first check land
    } catch (error) {
      problem.textContent = error.message;
    } finally {
      busy = false;
    }
  });
  live.addEventListener("click", async event => {
    const id = event.target.dataset.stop;
    if (!id) return;
    event.target.disabled = true;
    try {
      await ask("DELETE", `/watch/${id}`);
      await refresh();
      field.focus({ preventScroll: true });
    } catch (error) {
      problem.textContent = error.message;
      event.target.disabled = false;
    }
  });
}

// Breaking the demo site. The steps come from the checks and alerts the workers recorded;
// the lane only acts them out, one at a time.
const knocks = document.getElementById("knocks");
const buttons = [...document.querySelectorAll("[data-run]")];
let following = null; // the run being acted out, or the first look for one

async function show(steps, i) {
  const step = steps[i], alerts = steps.slice(0, i + 1).filter(s => s.tone === "alert").length;
  lane.night(alerts === 1);
  if (step.tone === "alert" && alerts === 2) lane.cheer("demo");
  if (step.tone !== "alert") lane.light("demo", step.tone === "good" ? "up" : "down");
  lane.say(step.text);
  knocks.append(Object.assign(document.createElement("i"), { className: `t-${step.tone}` }));
  if (step.tone === "alert") lane.call(); else lane.thump();
  await lane.wait(1350);
}

// Follow a run to its end, whoever started it.
function follow() {
  return following ??= tale().finally(() => { following = null; });
}
async function tale() {
  let told = -1, alerts = 0;
  try {
    for (;;) {
      const { running, steps } = await (await fetch("/demo")).json();
      if (told < 0) {
        if (!running) return;
        told = Math.max(0, steps.length - 1); // joining late: start from now
        knocks.replaceChildren();
        buttons.forEach(b => { b.disabled = true; });
        lane.attend("demo");
        if (!steps.length) {
          lane.light("demo", "down");
          lane.say("The light is out. He is on his way to check.");
        }
      }
      while (told < steps.length) await show(steps, told++);
      alerts = steps.filter(s => s.tone === "alert").length;
      if (!running) break;
      await lane.wait(400);
    }
    if (alerts === 2) lane.say("He called out twice: once when it went down, once when it came back.");
  } catch {
    lane.say("Lost touch with the server. Please try again.");
  } finally {
    if (told >= 0) {
      lane.night(false);
      lane.light("demo", "up");
      lane.patrol(4000);
    }
    buttons.forEach(b => { b.disabled = false; });
    refresh();
  }
}
async function run(kind) {
  if (buttons[0].disabled) return;
  buttons.forEach(b => { b.disabled = true; });
  try { await fetch(`/demo/${kind}`, { method: "POST" }); } catch { /* follow() reports it */ }
  await following; // the first look may have come back empty just before this run began
  follow();
}
if (buttons.length) {
  buttons.forEach(b => b.addEventListener("click", () => run(b.dataset.run)));
  follow();
}
