// The order builder and the road map. Without this script the page is one plain form and a still map.
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
const root = document.documentElement;
root.classList.add("js-on");
if (!still) root.classList.add("motion");

// Build your order: one question at a time.
const form = document.querySelector(".builder");
const panels = [...form.querySelectorAll("[data-panel]")];
// Looked up by id: form.elements.item is a built-in method, not the field named "item".
const fields = Object.fromEntries(["item", "quantity", "city"].map((id) => [id, form.querySelector(`#${id}`)]));

function show(index, focus = true) {
  panels.forEach((panel, i) => { panel.hidden = i !== index; panel.classList.toggle("on", i === index); });
  summarise();
  if (focus) panels[index].querySelector("legend").focus({ preventScroll: true });
}

const lorry = form.querySelector(".rig");
const crates = lorry.querySelector(".crates");

// The little truck shows what has been chosen so far: its cargo, how much of it, and where it is going.
function load(item, city) {
  const count = item ? Math.min(12, Math.max(1, Math.round(Number(fields.quantity.value) || 1))) : 0;
  while (crates.children.length < count) crates.append(document.createElement("b"));
  while (crates.children.length > count) crates.lastChild.remove();
  lorry.querySelector(".cargo").textContent = item || "Your goods here";
  lorry.querySelector(".sign").textContent = city ? `To ${city}` : "";
}

function summarise() {
  const item = fields.item.value.trim();
  const city = fields.city.value.trim();
  load(item, city);
  form.querySelector(".summary").textContent = item && city ? `${fields.quantity.value} × ${item}, to ${city}` : "";
  for (const tile of form.querySelectorAll("[data-fill]")) tile.setAttribute("aria-pressed", String(fields[tile.dataset.fill].value === tile.dataset.value));
}

// Moving forward needs a valid answer to the question on screen.
function go(index) {
  const current = panels.findIndex((panel) => !panel.hidden);
  if (index > current && ![...panels[current].querySelectorAll("input")].every((input) => input.reportValidity())) return;
  show(index);
}

for (const tile of form.querySelectorAll("[data-fill]")) {
  tile.addEventListener("click", () => {
    fields[tile.dataset.fill].value = tile.dataset.value;
    summarise();
  });
}
for (const button of form.querySelectorAll("[data-go]")) button.addEventListener("click", () => go(Number(button.dataset.go)));
for (const button of form.querySelectorAll("[data-step]")) {
  button.addEventListener("click", () => {
    fields.quantity.value = Math.max(1, (Number(fields.quantity.value) || 0) + Number(button.dataset.step));
    summarise();
  });
}
// Enter moves to the next question instead of sending a half-filled form.
form.addEventListener("keydown", (event) => {
  const current = panels.findIndex((panel) => !panel.hidden);
  if (event.key !== "Enter" || event.target.tagName !== "INPUT" || current === panels.length - 1) return;
  event.preventDefault();
  go(current + 1);
});
form.addEventListener("input", summarise);
show(0, false);

// Ride along: the little truck drives the road to whichever stop is tapped.
const route = document.querySelector("#route");
const rig = document.querySelector("#rig");
const stops = [...document.querySelectorAll(".stop")];
const photo = document.querySelector(".postcard img");
const caption = document.querySelector(".postcard figcaption");
const next = document.querySelector(".next");
const total = route.getTotalLength();

// How far along the road each stop sits.
const marks = stops.map((stop) => {
  let best = 0;
  let nearest = Infinity;
  for (let length = 0; length <= total; length += 2) {
    const point = route.getPointAtLength(length);
    const gap = Math.hypot(point.x - stop.dataset.x, point.y - stop.dataset.y);
    if (gap < nearest) [nearest, best] = [gap, length];
  }
  return best;
});

let at = marks[0];
let current = 0;
let frame = 0;
function place(length) {
  at = length;
  const point = route.getPointAtLength(length);
  rig.setAttribute("transform", `translate(${point.x} ${point.y})`);
}

function drive(index) {
  current = index;
  stops.forEach((stop, i) => stop.setAttribute("aria-pressed", String(i === index)));
  const stop = stops[index];
  caption.textContent = stop.dataset.line;
  next.textContent = index === stops.length - 1 ? "Back to the start" : "Drive to the next stop";
  if (!still) photo.classList.add("swap");
  photo.src = stop.dataset.photo;
  photo.alt = stop.dataset.alt;
  photo.decode().catch(() => {}).then(() => photo.classList.remove("swap"));

  cancelAnimationFrame(frame);
  if (still) return place(marks[index]);
  const from = at;
  const started = performance.now();
  const move = (now) => {
    const t = Math.min(1, (now - started) / 900);
    place(from + (marks[index] - from) * (1 - (1 - t) ** 3));
    if (t < 1) frame = requestAnimationFrame(move);
  };
  frame = requestAnimationFrame(move);
}

stops.forEach((stop, index) => stop.addEventListener("click", () => drive(index)));
next.addEventListener("click", () => drive((current + 1) % stops.length));
place(at);
