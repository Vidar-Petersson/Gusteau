// A slice in the example week opens its recipe. Without this it only leads to the recipe.
const week = document.querySelector(".strip");

week.addEventListener("click", (event) => {
  const link = event.target.closest("a");
  if (!link) return;
  event.preventDefault();
  const recipe = document.querySelector(link.hash);
  for (const dish of document.querySelectorAll(".dish")) dish.open = dish === recipe;

  // Show as much of the recipe as there is room for with the week still in view.
  const hidden = recipe.getBoundingClientRect().bottom - innerHeight;
  const room = week.getBoundingClientRect().top - 24;
  if (hidden > 0 && room > 0) scrollBy({ top: Math.min(hidden, room) });
});
