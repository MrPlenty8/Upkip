// The order builder and the road map. Without this script the page is one plain form and a still map.
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
const root = document.documentElement;
root.classList.add("js-on");
if (!still) root.classList.add("motion");

// Build your order: one question at a time.
const form = document.querySelector(".builder");
const panels = [...form.querySelectorAll("[data-panel]")];
// Looked up by id: form.elements.item is a built-in method, not the field named "item".
const fields = Object.fromEntries(["item", "quantity", "city", "name", "phone", "email"].map((id) => [id, form.querySelector(`#${id}`)]));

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
  lorry.querySelector(".sign").textContent = city ? `To ${city.length > 24 ? `${city.slice(0, 23).trim()}…` : city}` : "";
}

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// What to ship: one thing on each line.
const goods = () => fields.item.value.split("\n").map((line) => line.trim()).filter(Boolean);

function summarise() {
  const list = goods();
  const item = list.join(", ");
  const city = fields.city.value.trim();
  load(list.length > 1 ? `${list[0]} +${list.length - 1} more` : item, city);
  form.querySelector(".many").textContent = list.length > 1 ? "How many in total?" : "How many?";
  form.querySelector(".summary").textContent = item && city ? `${list.length > 1 ? `${item} (${fields.quantity.value} in total)` : `${fields.quantity.value} × ${item}`}, to ${city}` : "";
  for (const tile of form.querySelectorAll("[data-fill]")) tile.setAttribute("aria-pressed", String(tile.dataset.fill === "item" ? list.includes(tile.dataset.value) : city === tile.dataset.value));
}

// Moving forward needs a valid answer to the question on screen.
function go(index) {
  const current = panels.findIndex((panel) => !panel.hidden);
  closePlaces();
  if (current === 0) {
    const list = goods();
    fields.item.value = list.join("\n");
    if (Number(fields.quantity.value) < list.length) fields.quantity.value = list.length; // At least one of each.
  }
  if (index > current && ![...panels[current].querySelectorAll("input, textarea")].every((input) => input.reportValidity())) return;
  show(index);
}

for (const tile of form.querySelectorAll("[data-fill]")) {
  tile.addEventListener("click", () => {
    const { fill, value } = tile.dataset;
    if (fill === "item") {
      // Adds a line, or takes it away again.
      const list = goods();
      const next = (list.includes(value) ? list.filter((line) => line !== value) : [...list, value]).join("\n");
      if (next.length <= fields.item.maxLength) fields.item.value = next;
    } else fields[fill].value = value;
    closePlaces();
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
// Suggest real addresses from Google while the address is typed. Anything typed is still accepted.
const googleKey = typeof GOOGLE_KEY === "string" ? GOOGLE_KEY : ""; // An older or missing config.js must not stop the form.
const places = form.querySelector(".places");
const placeList = places.querySelector("ul");
const placeNote = places.querySelector(".place-note");
const placeCount = form.querySelector("#places-count");
let lookup = new AbortController();
let active = -1;

function closePlaces() {
  lookup.abort();
  closeList();
}

function closeList() {
  places.hidden = true;
  placeList.replaceChildren();
  placeCount.textContent = "";
  active = -1;
  if (googleKey) fields.city.setAttribute("aria-expanded", "false");
  fields.city.removeAttribute("aria-activedescendant");
}

function choosePlace(option) {
  fields.city.value = option.dataset.value;
  closePlaces();
  summarise();
}

// A line under the box, so it is always clear what the suggestions are doing.
function tell(message) {
  closeList();
  placeNote.textContent = message;
  places.hidden = false;
}

function showPlaces(found) {
  closeList();
  if (!found.length) return tell("No match on Google Maps. Keep what you typed.");
  placeNote.textContent = "Not listed? Keep what you typed.";
  found.forEach((place, i) => {
    const option = document.createElement("li");
    option.id = `place-${i}`;
    option.role = "option";
    option.ariaSelected = "false";
    option.dataset.value = place.text.text;
    const area = document.createElement("small");
    area.textContent = place.structuredFormat.secondaryText?.text ?? "";
    option.append(place.structuredFormat.mainText.text, area);
    option.addEventListener("click", () => choosePlace(option));
    placeList.append(option);
  });
  places.hidden = false;
  placeCount.textContent = `${found.length} suggested. Use the up and down arrows to choose.`;
  fields.city.setAttribute("aria-expanded", "true");
}

async function findPlaces() {
  lookup.abort();
  const input = fields.city.value.trim();
  if (input.length < 3) return closePlaces();
  lookup = new AbortController();
  const { signal } = lookup;
  if (!placeList.children.length) tell("Searching Google Maps…"); // Otherwise the last list stays until the new one is here.
  await pause(300); // Wait for a gap in the typing, because each lookup counts towards the Google bill.
  if (signal.aborted) return;
  try {
    const reply = await fetch("https://places.googleapis.com/v1/places:autocomplete", {
      method: "POST",
      signal,
      headers: {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": googleKey,
        "X-Goog-FieldMask": "suggestions.placePrediction.text.text,suggestions.placePrediction.structuredFormat",
      },
      body: JSON.stringify({ input, languageCode: "en" }),
    });
    if (!reply.ok) throw new Error(`Google answered ${reply.status}. Check the key in config.js.`);
    const found = ((await reply.json()).suggestions ?? []).map((s) => s.placePrediction).filter((p) => p?.text.text.length <= fields.city.maxLength);
    if (!signal.aborted) showPlaces(found);
  } catch (error) {
    if (signal.aborted) return;
    console.warn("No address suggestions:", error.message); // The form works without them.
    tell("Suggestions are not available right now. Type your full address.");
  }
}

if (googleKey) {
  for (const [name, value] of Object.entries({ role: "combobox", "aria-autocomplete": "list", "aria-controls": "places", "aria-expanded": "false" })) fields.city.setAttribute(name, value);
  fields.city.addEventListener("input", findPlaces);
  // Closed by a finished click, not when the box loses focus: closing early moves the Next button away from the pointer.
  document.addEventListener("click", (event) => { if (event.target !== fields.city) closePlaces(); });
  fields.city.addEventListener("keydown", (event) => {
    const options = [...placeList.children];
    if (event.key === "Tab") closePlaces();
    if (!options.length) return;
    if (event.key === "Escape") closePlaces();
    else if (event.key === "Enter" && active >= 0) {
      event.stopPropagation();
      event.preventDefault();
      choosePlace(options[active]);
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      active = event.key === "ArrowDown" ? (active + 1) % options.length : (active <= 0 ? options.length : active) - 1;
      options.forEach((option, i) => { option.ariaSelected = String(i === active); });
      fields.city.setAttribute("aria-activedescendant", options[active].id);
    }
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

// Send the request to the team. The same id goes with every try, so a retry is never stored twice.
const problem = form.querySelector(".problem");
const sendButton = form.querySelector('[type="submit"]');
const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) => n.toString(16).padStart(2, "0")).join("");
let id = newId();
form.addEventListener("input", () => { problem.textContent = ""; });

async function send() {
  const body = new URLSearchParams(new FormData(form));
  body.set("id", id);
  body.set("item", goods().join(", "));
  for (const wait of [1500, 4000, 0]) {
    try {
      const reply = await fetch(form.action, { method: "POST", body, headers: { Accept: "application/json" }, signal: AbortSignal.timeout(15000) });
      if (reply.ok) return { ref: (await reply.json()).ref };
      if (reply.status === 422) return { error: (await reply.json()).error };
    } catch { /* no connection or no answer: try again */ }
    if (wait) await pause(wait);
  }
  return { error: `We could not send your request. Your answers are still here, so please try again.${CONTACT ? ` Or contact us: ${CONTACT}` : ""}` };
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (sendButton.disabled) return;
  problem.textContent = "";
  if (!fields.phone.value.trim() && !fields.email.value.trim()) {
    problem.textContent = "Add a phone number or an email, so we can reply.";
    fields.phone.focus();
    return;
  }
  sendButton.disabled = true;
  sendButton.textContent = "Sending…";
  const result = await send();
  sendButton.disabled = false;
  sendButton.textContent = "Get my quote";
  if (result.error) {
    problem.textContent = result.error;
    return;
  }
  form.querySelector(".ref").textContent = result.ref;
  show(4);
});
form.querySelector(".again").addEventListener("click", () => {
  id = newId();
  for (const key of ["item", "city"]) fields[key].value = "";
  fields.quantity.value = 1;
  form.querySelector("#details").value = "";
  show(0);
});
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
