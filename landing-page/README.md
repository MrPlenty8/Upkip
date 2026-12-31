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
The logo and all artwork were drawn for Upkip; no names, logos, photos or text from that site are used.
