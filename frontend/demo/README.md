# Demo video

`record.mjs` drives the app in a browser with Playwright and records a captioned tour of
its main features, in Hebrew, on the made-up demonstration data (D21). Nothing in it is
real, so the video can be shared.

1. A local database with the demonstration data, and the built app on it:

   ```
   npm run build
   # in the repository root, against an empty local database
   uv run alembic upgrade head
   uv run python -m app.cli demo-data
   APP_ORIGIN=http://localhost:8766 COOKIE_SECURE=false uv run uvicorn --factory app.serve:production --port 8766
   ```

2. Record (about four minutes). It changes the data (runs the scheduler, saves drafts), so
   load fresh demonstration data before recording again:

   ```
   read -rs "DEMO_PASSWORD?Demo password: " && DEMO_PASSWORD="$DEMO_PASSWORD" node demo/record.mjs http://localhost:8766 demo/out; unset DEMO_PASSWORD
   ```

   It writes `demo/out/aero-assistant-demo.webm` (git-ignored). `DEMO_SHOTS=<folder>` also
   saves a picture of every scene, to check the captions.

3. For an MP4 that plays everywhere:

   ```
   ffmpeg -i demo/out/aero-assistant-demo.webm -c:v libx264 -crf 20 -pix_fmt yuv420p -movflags +faststart aero-assistant-demo.mp4
   ```

   Without ffmpeg installed, `uvx --from imageio-ffmpeg python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"` prints the path of one.

When a screen changes, the tour may need its button or field names updated.
