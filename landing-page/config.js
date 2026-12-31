// Where the Upkip app runs. Change this one line when the site goes live.
const APP_URL = "http://localhost:3000";

for (const link of document.querySelectorAll("[data-app]")) {
  link.href = APP_URL + link.dataset.app;
}
