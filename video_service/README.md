# GTM video service (Remotion)

Video templates and a small render server for the Content pillar. The Python side
(`pillars/content/media/`) builds the props and calls this server. When the server is not
running, Python falls back to practice mode: it saves the props JSON and reports
`practice_not_rendered`. It never claims a video exists when none was made.

## Templates

| Composition    | Size      | Used for                                   |
|----------------|-----------|--------------------------------------------|
| `Vertical916`  | 1080x1920 | TikTok, Reels, Shorts, Facebook            |
| `Square11`     | 1080x1080 | LinkedIn feed                              |
| `Landscape169` | 1920x1080 | YouTube long videos, X                     |

All three share one layout (`src/MainVideo.tsx`):

- camera clip (full frame) or timed b-roll clips; a soft canvas card layout when neither exists
- hook card for the first 3 seconds (rounded white card, coral marker)
- burned-in captions, a few words at a time, with the spoken word on a periwinkle pill
- optional logo badge, voiceover track and background music with volume
- safe margins per platform (`src/layout.ts`) so text never sits under app buttons

Brand defaults: canvas `#eef2ff`, ink `#111827`, accent `#8ea9f8`, coral `#e17066`, black `#0d0e12`.

## Props

The full contract is `src/types.ts` (`VideoProps`). Python mirrors it in
`pillars/content/media/models.py` (`VideoProps.to_payload()` gives camelCase JSON).
See `samples/sample-props.json`. Times are in seconds. The video length is `durationSec`
when given, otherwise the last caption, segment or b-roll end plus half a second.

Media `src` values can be:

- an `http(s)` URL (Pexels or Pixabay links work as is);
- an absolute local path inside `MEDIA_ROOT` (the server rewrites it to its own `/media/` URL);
- a relative path to a file in `public/`.

Local paths outside `MEDIA_ROOT` are refused with HTTP 400.

## Setup

Node 18+ is needed. On this machine keep the npm cache on drive D:

```bash
cd video_service
npm install --cache D:/GTM-suite/.npm-cache
npx tsc --noEmit          # type check
```

Rendering needs a Chromium. Remotion downloads its own headless shell on first render
(about 100 MB). To use an installed Chrome instead, set
`REMOTION_BROWSER_EXECUTABLE` (server) or pass `--browser-executable` (CLI):

```bash
# preview the templates in the browser
npx remotion studio src/index.ts

# one-off render from the CLI
npx remotion render src/index.ts Vertical916 out/sample.mp4 --props=samples/sample-props.json \
  --browser-executable="C:/Program Files/Google/Chrome/Application/chrome.exe"
```

## Render server

```bash
npm run server        # same as: npx tsx src/server.ts
```

| Env var                       | Default                       | Meaning                                    |
|-------------------------------|-------------------------------|--------------------------------------------|
| `VIDEO_SERVICE_HOST`          | `127.0.0.1`                   | bind address                               |
| `VIDEO_SERVICE_PORT`          | `3123`                        | port                                       |
| `MEDIA_ROOT`                  | `<repo>/data/media`           | only folder local media may come from      |
| `RENDER_OUT_DIR`              | `<repo>/data/renders/video`   | only folder MP4s may be written to         |
| `REMOTION_BUNDLE_DIR`         | `video_service/.remotion/bundle` | where the webpack bundle is kept        |
| `REMOTION_BROWSER_EXECUTABLE` | (unset: Remotion downloads)   | path to an installed Chrome                |
| `VIDEO_SERVICE_TOKEN`         | (unset: no auth)              | if set, requests need `Authorization: Bearer <token>` |
| `RENDER_TIMEOUT_MS`           | `600000`                      | max time for one request                   |

Remotion writes frame files to the OS temp folder while rendering. If drive C: is low on
space, start the server with `TEMP` and `TMP` pointing to a folder on D:.

`MEDIA_ROOT` must match the Python side's `MEDIA_WORK_DIR` (both default to `<repo>/data/media`),
so voice files and camera clips written by Python can be served to the renderer.

### API

`GET /health`

```json
{ "ok": true, "service": "gtm-video-service", "compositions": ["Vertical916", "Square11", "Landscape169"],
  "bundled": false, "rendering": false, "queued": 0, "outDir": "...", "mediaRoot": "..." }
```

`POST /render`

```json
{ "composition": "Vertical916", "props": { "hookText": "...", "captions": [] }, "outFile": "tiktok_abc.mp4" }
```

Answer on success (HTTP 200):

```json
{ "outFile": "D:/GTM-suite/data/renders/video/tiktok_abc.mp4", "durationSec": 12.5,
  "composition": "Vertical916", "width": 1080, "height": 1920, "fps": 30, "renderMs": 41000 }
```

Errors: HTTP 400 for bad input (unknown composition, media outside `MEDIA_ROOT`,
`outFile` outside `RENDER_OUT_DIR` or not `.mp4`), HTTP 401 for a wrong token, HTTP 500 for
render failures. Body: `{ "error": "..." }`. Renders run one at a time; extra requests wait.

## Files

```
src/index.ts          Remotion entry (registerRoot)
src/Root.tsx          the 3 compositions + duration from props
src/MainVideo.tsx     shared layout
src/components/       captions, hook card, segment card, media and sound layers
src/layout.ts         sizes, safe margins, caption paging, duration
src/types.ts          props contract and brand defaults
src/server.ts         HTTP render server
samples/              example props
```
