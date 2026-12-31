// Where the Upkip app runs, for example "https://app.example.com". Empty hides "Log in" and "Track shipment".
const APP_URL = "";
// A phone number or email shown if a request cannot be sent. Leave empty to show none.
const CONTACT = "";

if (APP_URL) {
  for (const link of document.querySelectorAll("[data-app]")) {
    link.href = APP_URL + link.dataset.app;
    link.hidden = false;
  }
}
