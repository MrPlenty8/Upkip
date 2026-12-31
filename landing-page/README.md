# Upkip landing page

A static page: no build step. Its buttons hand over to the Upkip app.

Preview it from the repository root:

    python3 -m http.server 4000 -d landing-page

Then open http://localhost:4000. The app must be running for the buttons to work.

Before publishing, set `APP_URL` in `config.js` (and the matching fallback links in `index.html`) to the live address.

## Animation

`motion.css` and `animate.js` add the movement. Visitors can switch it off with the button in the corner, and it starts off for anyone whose device asks for reduced motion.

## Design and image credits

Layout, truck illustration and icons: the Figma Community file
["Free Logistic Landing Page UI – Website Design Template"](https://www.figma.com/community/file/1593925349548064189),
adapted for Upkip. Figma publishes free community files under CC BY 4.0, which asks for this credit.

Photos, from Pexels under the [Pexels licence](https://www.pexels.com/license/) (free for commercial use):

- `assets/hero.jpg`: [warehouse worker](https://www.pexels.com/photo/8069548/), uploaded by Lagos Food Bank Initiative.
- `assets/truck-highway.jpg`: [container truck on a South African highway](https://www.pexels.com/photo/14005602/).

The people shown are not Upkip staff, so don't caption them as such or present them as endorsing Upkip.
The hero cartons carry another company's brand, and the truck carries a haulier's name. Replace these with photos of your own team when you have them.
