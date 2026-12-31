# Upkip landing page

A static page: no build step. Its buttons and quote box hand over to the Upkip app.

Preview it from the repository root:

    python3 -m http.server 4000 -d landing-page

Then open http://localhost:4000. The app must be running for the buttons to work.

Before publishing, set `APP_URL` in `config.js` (and the matching fallback links in `index.html`) to the live address.

## Animation

`motion.css` and `animate.js` add the movement. It stays off for anyone whose device asks for reduced motion.

## Design and artwork

The layout and colour mood follow a Cape Town bus tour booking page chosen as a reference.
No names, logos, photos or text from that site are used. The logo was drawn for Upkip.

`assets/upkip-truck.webp` is a mock-up: a photo of a white truck repainted in an Upkip livery. It is not a real
Upkip vehicle. The photo comes from the Figma Community file
["Free Logistic Landing Page UI"](https://www.figma.com/community/file/1593925349548064189) (CC BY 4.0); the file does not
say where the photo itself came from, so confirm that, or use your own vehicle, before publishing.

Photos from Pexels, under the [Pexels licence](https://www.pexels.com/license/):

| File | Photo |
| --- | --- |
| `cliff-road.jpg` | https://www.pexels.com/photo/33641513/ |
| `mountain-road.jpg` | https://www.pexels.com/photo/39368550/ |
| `picking.jpg` | https://www.pexels.com/photo/8069576/ |
| `stock-check.jpg` | https://www.pexels.com/photo/8069551/ |
| `warehouse.jpg` | https://www.pexels.com/photo/8069548/ |
| `market.jpg` | https://www.pexels.com/photo/41181245/ |
| `port.jpg` | https://www.pexels.com/photo/16015233/ |

The people shown are not Upkip staff, so don't caption them as such. Some cartons carry other companies' brands.
