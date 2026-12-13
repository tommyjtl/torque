# Torque Web

Screw Atlas is at `/screw/`. Its measurement guide is part of the same page at `/screw/#dimensions`. The root redirects to the atlas.

From this directory, run `python3 -m http.server 8468 --directory public` for local development. Open `http://localhost:8468/screw/`.

After editing `screw/viewer-source.js`, rebuild the browser bundle with:

```sh
bun build screw/viewer-source.js --format=iife --minify --outfile=public/screw/assets/viewer.js
```

When changing an asset cached by the service worker, bump the cache version in `public/screw/sw.js`. To deploy, run `fly deploy --remote-only --ha=false` from this directory. Fly serves `public/` with nginx using one autostopping machine.
