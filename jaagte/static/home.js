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
    if (response.ok) return;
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
      await ask("POST", "/watch", { url: field.value });
      field.value = "";
      await refresh();
      document.getElementById("mine").scrollIntoView({ block: "nearest", behavior: "smooth" });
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

// Breaking the demo site.
const story = document.getElementById("story");
let following = false;

function tell(steps) {
  if (steps.length < story.children.length) story.replaceChildren();
  steps.forEach((step, i) => {
    const line = story.children[i] ?? story.appendChild(document.createElement("li"));
    if (line.textContent !== step.text) line.textContent = step.text;
    line.className = `t-${step.tone}`;
  });
}

// Follow a run to its end, whoever started it.
async function follow() {
  if (following) return;
  following = true;
  const buttons = document.querySelectorAll("[data-run]");
  try {
    for (;;) {
      const { running, steps } = await (await fetch("/demo")).json();
      buttons.forEach(b => { b.disabled = running; });
      tell(running && !steps.length ? [{ tone: "wait", text: "The site is broken. Waiting for the next check." }] : steps);
      refresh();
      if (!running) break;
      await new Promise(done => setTimeout(done, 700));
    }
  } catch {
    tell([{ tone: "wait", text: "Lost touch with the server. Please try again." }]);
    buttons.forEach(b => { b.disabled = false; });
  } finally {
    following = false;
  }
}
if (story) {
  document.querySelector(".choices").addEventListener("click", async event => {
    const kind = event.target.dataset.run;
    if (!kind) return;
    story.replaceChildren();
    try { await fetch(`/demo/${kind}`, { method: "POST" }); } catch { /* follow() reports it */ }
    follow();
  });
  follow();
}
