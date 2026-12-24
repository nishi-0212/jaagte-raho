"use strict";
// The houses, drawn once for every page.
const ROOFS = [
  '<path class="wall" d="M18 62h84v88H18z"/><path class="roof" d="M8 64 60 22l52 42z"/>',
  '<path class="wall" d="M18 46h84v104H18z"/><path class="roof" d="M10 38h100v10H10zM72 18h20v20H72z"/>',
  '<path class="wall" d="M18 62h84v88H18z"/><path class="roof" d="M14 62C16 34 40 26 60 14c20 12 44 20 46 48z"/>',
];
const DOOR = '<path class="door" d="M66 150v-40a11 11 0 0 1 22 0v40z"/>';
const PANE = '<path class="pane" d="M30 84h24v26H30z"/><path class="bars" d="M42 84v26M30 97h24"/>';
const house = n => ROOFS[n % 3] + PANE + DOOR;
document.querySelectorAll(".stage .lot").forEach((lot, n) => {
  lot.innerHTML = `<svg viewBox="0 0 120 152" aria-hidden="true">${house(n + 1)}</svg>`;
});
