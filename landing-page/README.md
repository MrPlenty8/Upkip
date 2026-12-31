# Upkip landing page

A static page: no build step. Its buttons hand over to the Upkip app.

Preview it from the repository root:

    python3 -m http.server 4000 -d landing-page

Then open http://localhost:4000. The app must be running for the buttons to work.

Before publishing, set `APP_URL` in `config.js` (and the matching fallback links in `index.html`) to the live address.

## Animation

`motion.css` and `animate.js` add the movement. It stays off for anyone whose device asks for reduced motion.

## Artwork and credits

The logo (`assets/logo.svg`) and all the cartoon artwork in `index.html` were drawn for Upkip. The people and vehicles are not real.

The page layout follows the Figma Community file
["Free Logistic Landing Page UI – Website Design Template"](https://www.figma.com/community/file/1593925349548064189).
Figma publishes free community files under CC BY 4.0, which asks for this credit.
