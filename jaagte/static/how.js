"use strict";
// Two drawings to play with. The first follows the same rule as jaagte/decide.py.
const { again, sound, burst, still, wait } = site;
const at = (node, x, ms = 0) => {
  node.style.transition = ms && !still.matches ? `translate ${ms}ms linear` : "none";
  node.style.translate = `${x}px 0`;
};

const door = document.getElementById("door"), beats = document.getElementById("beats"), verdict = document.getElementById("verdict");
const guard = door.querySelector(".man"), home = door.querySelector(".lot");
let down = false, streak = 0;
function knock(ok) {
  again(guard, "thump");
  sound("knock");
  streak = ok === down ? streak + 1 : 0; // only surprises count
  const mark = kind => {
    beats.append(Object.assign(document.createElement("i"), { className: kind }));
    while (beats.children.length > 11) beats.firstChild.remove();
  };
  mark(ok ? "ok" : "no");
  home.dataset.status = ok ? "up" : "down";
  if (streak === (down ? 2 : 3)) {
    down = !down;
    streak = 0;
    mark("al");
    again(guard, "call");
    sound("call");
    if (!down) burst(home);
    verdict.textContent = down ? "Three misses in a row. A real outage, so he calls out." : "Two good answers in a row. It is back, so he calls once more.";
  } else if (down) verdict.textContent = ok ? "One good answer. He waits for another, to be sure." : "Still down. He has already called, so he stays quiet.";
  else verdict.textContent = ok ? (beats.children.length > 1 && beats.children[beats.children.length - 2].className === "no" ? "Only a blip. Nobody was woken for nothing." : "All is well.") : `${streak} of 3 missed. Too early to call.`;
  door.classList.toggle("out", down);
  door.querySelector(".man").classList.toggle("red", down);
}
document.querySelectorAll("[data-answer]").forEach(b => b.addEventListener("click", () => knock(b.dataset.answer === "ok")));

const race = document.getElementById("race"), result = document.getElementById("result"), go = document.getElementById("go");
const jaggu = document.getElementById("jaggu"), raghu = document.getElementById("raghu");
let races = 0;
const middle = () => race.clientWidth / 2;
function line() {
  at(guard, middle() - 145);
  at(jaggu, 6);
  at(raghu, race.clientWidth - 106);
  raghu.classList.add("left");
}
async function run(man, x, ms) {
  man.classList.add("walking", "hurry");
  at(man, x, ms);
  await wait(still.matches ? 0 : ms);
  man.classList.remove("walking", "hurry");
}
go.addEventListener("click", async () => {
  go.disabled = true;
  race.querySelector(".claim")?.remove();
  race.querySelector(".lot").dataset.status = "down";
  line();
  await wait(50);
  result.textContent = "Off they go.";
  const slow = 1500 + Math.random() * 300, fast = slow - 350 - Math.random() * 350, first = Math.random() < .5;
  const winner = first ? jaggu : raghu, loser = first ? raghu : jaggu;
  const spot = man => man === jaggu ? middle() - 145 : middle() + 50;
  const late = run(loser, spot(loser), slow);
  await run(winner, spot(winner), fast);
  races++;
  race.append(Object.assign(document.createElement("div"), { className: "claim", textContent: `Claimed by ${first ? "Jaggu" : "Raghu"}` }));
  again(winner, "call");
  sound("call");
  result.textContent = `${first ? "Jaggu" : "Raghu"} got there first, and calls out.`;
  await late;
  await wait(900);
  result.textContent = `${first ? "Raghu" : "Jaggu"} sees the claim, and goes back without a word.`;
  loser.classList.toggle("left", loser === jaggu);
  await run(loser, loser === jaggu ? 6 : race.clientWidth - 106, 1600);
  loser.classList.toggle("left", loser === raghu);
  result.textContent = `${races} ${races === 1 ? "outage" : "outages"}, ${races} ${races === 1 ? "call" : "calls"}. Never two for one.`;
  go.textContent = "Race again";
  go.disabled = false;
});
addEventListener("resize", () => { if (!go.disabled) line(); });
line();
