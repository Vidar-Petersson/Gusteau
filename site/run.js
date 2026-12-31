// Plays the run where the first plan was sent back. The page shows all of it from the start,
// and show() draws it as it was at one point in time.
const steps = [...document.querySelectorAll(".run li")];
const button = document.querySelector(".band button");
const speed = 10;

// When each step starts, in ms. Claude plans for a while and then hands the plan in. The code
// answers at once, but its answer gets time to be read.
const starts = [0];
for (const step of steps.slice(0, -1)) {
  const seconds = step.querySelector("[data-seconds]")?.dataset.seconds;
  starts.push(starts.at(-1) + (seconds ? (seconds * 1000) / speed + 1200 : 3500));
}

let frame = 0;

function show(time) {
  steps.forEach((step, i) => {
    const clock = step.querySelector("[data-seconds]");
    step.classList.toggle("later", time < starts[i]);
    if (!clock) return;
    const passed = (Math.max(time - starts[i], 0) * speed) / 1000;
    step.classList.toggle("planning", passed < clock.dataset.seconds);
    clock.textContent = Math.min(passed, clock.dataset.seconds).toFixed(1);
  });
}

// Small screens cannot hold the whole run. Leave visitors who have scrolled away alone.
function follow(i) {
  const { top, bottom } = steps[Math.max(i - 1, 0)].getBoundingClientRect();
  if (bottom > 0 && top < innerHeight) steps[i].scrollIntoView({ block: "nearest" });
}

function stop() {
  cancelAnimationFrame(frame);
  frame = 0;
  show(Infinity);
  button.textContent = "Play it again";
}

function play() {
  const began = performance.now();
  let current = -1;
  const next = (now) => {
    const time = Math.max(now - began, 0);
    const step = starts.findLastIndex((start) => start <= time);
    if (step !== current) follow((current = step));
    if (step === steps.length - 1) return stop();
    show(time);
    frame = requestAnimationFrame(next);
  };
  frame = requestAnimationFrame(next);
  button.textContent = "Skip to the end";
}

button.addEventListener("click", () => (frame ? stop() : play()));
button.parentElement.hidden = false;
