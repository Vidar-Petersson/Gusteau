// The page works without this file. It adds two things: picking a meal in the pan, and
// remembering what has been ticked off the shopping list.

const dishes = {
  porridge: { name: "Porridge with yoghurt, banana and plums", how: "made fresh" },
  chicken: { name: "Lime chicken with chilli and rice", cooked: "Sunday" },
  pasta: { name: "Pasta with beef sauce and parmesan", cooked: "Wednesday" },
  tacos: { name: "Black bean tacos with lime", cooked: "Friday" },
};
const weekend = ["Saturday", "Sunday"];

document.documentElement.classList.add("has-js");

// The first slice is drawn twice, so that the ring closes with every slice tucked under
// the next. Both copies move together, but only the first is a control.
const slices = [...document.querySelectorAll(".slice:not([aria-hidden])")];
const copies = (slice) => document.querySelectorAll(`.slice[data-i="${slice.dataset.i}"]`);

function describe({ day, meal, dish }) {
  const { cooked } = dishes[dish];
  if (!cooked) return "Made fresh";
  const boxed = meal === "lunch" && !weekend.includes(day);
  if (cooked === day) return boxed ? "Lunchbox, cooked the same day" : "Cooked the same day";
  return `${boxed ? "Lunchbox" : "Reheated"}, cooked on ${cooked}`;
}

function pick(slice) {
  const { day, meal, dish } = slice.dataset;
  for (const other of slices) {
    const picked = other === slice;
    other.setAttribute("aria-checked", picked);
    other.tabIndex = picked ? 0 : -1;
    copies(other).forEach((copy) => copy.classList.toggle("picked", picked));
  }
  const when = document.createElement("p");
  when.textContent = `${day} ${meal}`;
  const what = document.createElement("p");
  what.className = "big";
  what.textContent = dishes[dish].name;
  const how = document.createElement("p");
  how.className = "how"; // hidden on phones, where the pan is small
  how.textContent = describe(slice.dataset);
  const recipe = document.createElement("a");
  recipe.href = `#${dish}-recipe`;
  recipe.textContent = "Recipe";
  document.getElementById("meal").replaceChildren(when, what, how, recipe);
}

const pan = document.getElementById("pan");
pan.setAttribute("role", "radiogroup");
pan.setAttribute("aria-label", "The meals of the week");
slices.forEach((slice, i) => {
  const { day, meal, dish } = slice.dataset;
  slice.setAttribute("role", "radio");
  slice.setAttribute("aria-checked", "false");
  slice.setAttribute("aria-label", `${day} ${meal}: ${dishes[dish].name}`);
  slice.tabIndex = i === 0 ? 0 : -1;
  copies(slice).forEach((copy) => copy.addEventListener("click", () => pick(slice)));
  slice.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1, " ": 0, Enter: 0 }[event.key];
    if (step === undefined) return;
    event.preventDefault();
    const next = slices.at((i + step) % slices.length);
    pick(next);
    next.focus();
  });
});

// A link to a recipe opens it.
function openRecipe() {
  const target = document.getElementById(location.hash.slice(1));
  if (target?.matches("details")) target.open = true;
}
addEventListener("hashchange", openRecipe);
openRecipe();

// Private browsing can refuse storage; the list still works, it is just forgotten.
const key = "gusteau-bought";
let bought = [];
try {
  bought = JSON.parse(localStorage.getItem(key)) ?? [];
} catch {}
for (const box of document.querySelectorAll(".list input")) {
  box.checked = bought.includes(box.id);
  box.addEventListener("change", () => {
    const ids = [...document.querySelectorAll(".list input:checked")].map((b) => b.id);
    try {
      localStorage.setItem(key, JSON.stringify(ids));
    } catch {}
  });
}
