// Where the Upkip app runs. Change this one line when the site goes live.
const APP_URL = "http://localhost:3000";

for (const element of document.querySelectorAll("[data-app]")) {
  element.setAttribute(element.tagName === "FORM" ? "action" : "href", APP_URL + element.dataset.app);
}

for (const button of document.querySelectorAll("[data-step]")) {
  button.addEventListener("click", () => {
    const input = button.parentElement.querySelector("input");
    input.value = Math.max(1, (Number(input.value) || 0) + Number(button.dataset.step));
  });
}
