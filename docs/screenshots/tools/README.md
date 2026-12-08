# Screenshot tools

Regenerate the annotated images in `docs/screenshots/`. Each figure is an HTML page built
from the app's design tokens and rendered to PNG by Playwright; the callouts are placed from
element rectangles recorded during capture, so they follow the layout when it changes.

1. Build the app and the heatmap harness, and serve them with the API behind the preview
   proxy (place search needs `GEOAPIFY_API_KEY` in the backend's environment):

   ```bash
   cd backend && uv run --env-file .env python manage.py runserver   # :8000
   cd frontend && npm run build:harness && npx vite preview --mode harness --port 4790
   ```

2. From `frontend/` (its `node_modules` provide Playwright and Inter), capture, annotate and
   optimise. Captures open headed Chrome so the map renders on the GPU; raw files and the
   unoptimised figures go to `$SHOTS_DIR`, outside the repo.

   ```bash
   export SHOTS_DIR=/tmp/truckwx-shots
   node ../docs/screenshots/tools/capture.mjs     # or a list: desktop,heatmap,closeup,...
   node ../docs/screenshots/tools/annotate.mjs    # or a list of figure names
   cd .. && uv run --no-project --with imagequant --with pyoxipng --with pillow \
     python docs/screenshots/tools/optimize.py "$SHOTS_DIR/out" docs/screenshots
   ```

`optimize.py` quantises to 256 colours and fails if an image is 600 KB or more.
