# Upkip landing page

A static page: no build step. Its buttons and order builder hand over to the Upkip app.

Preview it from the repository root:

    python3 -m http.server 4000 -d landing-page

Then open http://localhost:4000. The app must be running for the buttons to work.

Before publishing, set `APP_URL` in `config.js` (and the matching fallback links in `index.html`) to the live address.

## How it behaves

- **Build your order**: what, how many, where. It ends on the app's `/request` page with those three filled in.
- **Ride along**: tapping a stop drives the truck there on the map and changes the photo.
- Without JavaScript the builder is one ordinary form. Devices that ask for reduced motion get no movement.

## Before publishing

- **The route is an assumption**: Johannesburg, Botswana, the Kazungula crossing, Zambia, then Lubumbashi.
  Confirm the real corridor, and the list of Congo towns in the builder.
- **The truck is a mock-up**: a photo of a white truck repainted in an Upkip livery and placed on a road photo.
  The truck photo comes from the Figma Community file
  ["Free Logistic Landing Page UI"](https://www.figma.com/community/file/1593925349548064189) (CC BY 4.0); the file does
  not say where the photo itself came from. Confirm that, or use your own vehicle.

## Artwork

The logo was drawn for Upkip. Map borders are from [Natural Earth](https://www.naturalearthdata.com/) (public domain);
the route and symbols on it are illustrative and not to survey accuracy.

Photos from Pexels, under the [Pexels licence](https://www.pexels.com/license/):

| File | Shows | Photo |
| --- | --- | --- |
| `desert-road.jpg` | Road below dunes, Namibia | https://www.pexels.com/photo/39260648/ |
| `sa-road.jpg` | Road and mountains, South Africa | https://www.pexels.com/photo/15885351/ |
| `johannesburg.jpg` | Johannesburg | https://www.pexels.com/photo/14660445/ |
| `botswana.jpg` | Chobe, Botswana | https://www.pexels.com/photo/39464990/ |
| `zambezi.jpg` | Victoria Falls Bridge (near, not on, the Kazungula crossing) | https://www.pexels.com/photo/3378996/ |
| `zambia.jpg` | Rural Zambia | https://www.pexels.com/photo/36467696/ |
| `congo.jpg` | Countryside, DR Congo (not Lubumbashi) | https://www.pexels.com/photo/34445925/ |
