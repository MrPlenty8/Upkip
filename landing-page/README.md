# Upkip landing page

A static page: no build step, so any web host can serve it. Its form sends each request straight to the
Outreach dashboard (`MrPlenty8/Upkeep-email-sys`), where the team sees it under Requests. No key is involved.

Preview it from the repository root:

    python3 -m http.server 4000 -d landing-page

Then open http://localhost:4000. **The form sends to the live dashboard, even from this preview.**

- The address requests go to is the `action` of the form in `index.html`.
- `config.js` has `WHATSAPP`, the number shown large in the footer (hidden while empty) and in the message if a
  request cannot be sent, and `APP_URL`. "Log in" and "Track shipment" stay
  hidden until `APP_URL` is set, because they need the Upkip app online.

## Address suggestions

While someone types an address, Google suggests matching places anywhere in the world, favouring those near the visitor. The address
they pick, or anything they type, is sent with the request. To turn suggestions on:

1. In [Google Cloud](https://console.cloud.google.com/), create a project, turn on billing and enable **Places API (New)**.
2. Create an API key. Under application restrictions choose **Websites** and add the website's address. Under API
   restrictions choose only **Places API (New)**. Visitors can see the key, so these limits are what protect it.
3. Under the API's quotas, set a daily limit on autocomplete requests, and add a budget alert.
4. Put the key in `GOOGLE_KEY` in `config.js` on the web host, not in Git.

Google's price list in December 2026 gives 10,000 lookups free each month, then $2.83 per 1,000. One visitor can use several. What
visitors type in this field goes to Google, so say so in the site's privacy notice. The "Google Maps" label under
the suggestions is required by Google.

After changing `styles.css`, `config.js` or `animate.js`, raise the number after `?v=` in `index.html`, so returning
visitors get the new file at once.

## How it behaves

- **Build your order**: a list of anything to ship with optional information, how many, where, with a small truck that loads as you go. It ends by asking for a name
  and a phone number or email. A failed send is tried three times, then keeps the answers and says so. Repeats are stored once.
- **Ride along**: tapping a stop drives the truck there on the map and changes the photo.
- Without JavaScript the builder is one ordinary form that still sends. Devices that ask for reduced motion get no movement.

## Suggested goods

The ten suggestions follow DR Congo's largest import groups in 2025 (UN Comtrade figures, read on
[Trading Economics](https://tradingeconomics.com/congo/imports-by-category) in December 2026). Fuel, sulphur and other
chemicals rank high too, but are left out because they need special permits and vehicles. Cement was left out on request.

## Before publishing

- **The route is an assumption**: Johannesburg, Botswana, the Kazungula crossing, Zambia, then Lubumbashi.
  Confirm the real corridor, and the list of Congo towns in the builder.
- **The hero photo was supplied by the owner**, with the truck's cab repainted red. It shows another carrier's name,
  slogan, fleet number and number plate. Before publishing, confirm you may use the photo and that carrier's branding,
  or replace it with a photo of your own truck.
- **Destinations**: the map shows routes to every mainland southern African country, DR Congo and Tanzania. Island
  states are not shown. Remove any you do not ship to.

## Artwork

The logo was drawn for Upkip. Map borders are from [Natural Earth](https://www.naturalearthdata.com/) (public domain);
the route and symbols on it are illustrative and not to survey accuracy.

Photos from Pexels, under the [Pexels licence](https://www.pexels.com/license/):

| File | Shows | Photo |
| --- | --- | --- |
| `sa-road.jpg` | Road and mountains, South Africa | https://www.pexels.com/photo/15885351/ |
| `johannesburg.jpg` | Johannesburg | https://www.pexels.com/photo/14660445/ |
| `botswana.jpg` | Chobe, Botswana | https://www.pexels.com/photo/39464990/ |
| `zambezi.jpg` | Victoria Falls Bridge (near, not on, the Kazungula crossing) | https://www.pexels.com/photo/3378996/ |
| `zambia.jpg` | Rural Zambia | https://www.pexels.com/photo/36467696/ |
| `congo.jpg` | Countryside, DR Congo (not Lubumbashi) | https://www.pexels.com/photo/34445925/ |
