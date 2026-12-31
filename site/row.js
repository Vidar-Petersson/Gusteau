// The row of slices moves by itself, see style.css. This lets the visitor drag and throw it.
// A click stops it, and the next one starts it again.
const row = document.querySelector(".row");
const slices = row.firstElementChild.children;
const animations = row.getAnimations({ subtree: true }).filter((a) => a instanceof CSSAnimation);
const loop = animations[0].effect.getTiming().duration; // ms for eight slices
const still = matchMedia("(prefers-reduced-motion: reduce)");

let held = false;
let stopped = false;
let travelled = 0;
let speed = 0; // px per ms, to the right
let last = { x: 0, time: 0 };
let frame = 0;

const width = () => slices[8].offsetLeft - slices[0].offsetLeft;

function move(distance) {
  const time = animations[0].currentTime - (distance / width()) * loop;
  for (const animation of animations) animation.currentTime = ((time % loop) + loop) % loop;
}

// Slow down to the usual pace, or to a stop.
function glide(now, before) {
  const pace = stopped ? 0 : -width() / loop;
  const passed = Math.min(now - before, 50);
  speed = pace + (speed - pace) * Math.exp(-passed / 500);
  move(speed * passed);
  if (Math.abs(speed - pace) > 0.002) frame = requestAnimationFrame((next) => glide(next, now));
  else if (!stopped) animations.forEach((animation) => animation.play());
}

row.addEventListener("pointerdown", (event) => {
  if (!event.isPrimary || event.button !== 0) return;
  row.setPointerCapture(event.pointerId);
  cancelAnimationFrame(frame);
  animations.forEach((animation) => animation.pause());
  held = true;
  travelled = speed = 0;
  last = { x: event.clientX, time: event.timeStamp };
});

row.addEventListener("pointermove", (event) => {
  if (!held || !event.isPrimary) return;
  const distance = event.clientX - last.x;
  const passed = Math.max(event.timeStamp - last.time, 1);
  speed = 0.6 * speed + 0.4 * (distance / passed);
  travelled += Math.abs(distance);
  move(distance);
  last = { x: event.clientX, time: event.timeStamp };
});

function release(event) {
  if (!held || !event.isPrimary) return;
  held = false;
  if (event.type === "pointerup" && travelled < 4) stopped = !stopped;
  if (event.timeStamp - last.time > 80) speed = 0; // held still before letting go
  if (!still.matches) frame = requestAnimationFrame((now) => glide(now, now));
}
row.addEventListener("pointerup", release);
row.addEventListener("pointercancel", release);
