# Upkip landing page

A static page: no build step. Its buttons hand over to the Upkip app.

Preview it from the repository root:

    python3 -m http.server 4000 -d landing-page

Then open http://localhost:4000. The app must be running for the buttons to work.

Before publishing, set `APP_URL` in `config.js` (and the matching fallback links in `index.html`) to the live address.

## Design and image credits

The layout, photos, truck artwork and icons in `assets/` come from the Figma Community file
["Free Logistic Landing Page UI – Website Design Template"](https://www.figma.com/community/file/1593925349548064189),
adapted for Upkip. Figma publishes free community files under CC BY 4.0, which asks for this credit.
The original sources of the photographs are not stated in the file, so confirm them, or replace them
with your own photos, before publishing the site.
