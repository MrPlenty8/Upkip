// Where the Upkip app runs, for example "https://app.example.com". Empty hides "Log in" and "Track shipment".
const APP_URL = "";
// A phone number or email shown if a request cannot be sent. Leave empty to show none.
const CONTACT = "";
// A Google Maps Platform key for address suggestions. Empty turns them off. Visitors can see this key, so in Google
// Cloud limit it to this website's address and to "Places API (New)". See README.md.
const GOOGLE_KEY = "";
// Only suggest places in the countries Upkip ships to. Google allows up to 15.
const COUNTRIES = ["cd", "zm", "za", "zw", "bw", "na", "ao", "mz", "mw", "tz", "sz", "ls"];

if (APP_URL) {
  for (const link of document.querySelectorAll("[data-app]")) {
    link.href = APP_URL + link.dataset.app;
    link.hidden = false;
  }
}
