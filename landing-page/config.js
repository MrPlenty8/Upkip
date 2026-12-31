// Where the Upkip app runs, for example "https://app.example.com". Empty hides "Log in" and "Track shipment".
const APP_URL = "";
// The WhatsApp number shown large in the footer, with its country code, starting with +. Empty hides it.
const WHATSAPP = "+27 61 515 6856";
// Shown if a request cannot be sent. Uses the WhatsApp number unless you put something else here.
const CONTACT = WHATSAPP;
// A Google Maps Platform key for address suggestions. Empty turns them off. Visitors can see this key, so in Google
// Cloud limit it to this website's address and to "Places API (New)". See README.md.
const GOOGLE_KEY = "";
// Only suggest places in the countries Upkip ships to. Google allows up to 15.
const COUNTRIES = ["cd", "zm", "za", "zw", "bw", "na", "ao", "mz", "mw", "tz", "sz", "ls"];

if (WHATSAPP) {
  const link = document.querySelector(".whatsapp");
  link.href = `https://wa.me/${WHATSAPP.replace(/\D/g, "")}`;
  link.querySelector(".number").textContent = WHATSAPP;
  link.hidden = false;
}
if (APP_URL) {
  for (const link of document.querySelectorAll("[data-app]")) {
    link.href = APP_URL + link.dataset.app;
    link.hidden = false;
  }
}
