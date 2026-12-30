// Small HTTP render server for the GTM Suite.
//
//   GET  /health   -> { ok, service, compositions, bundled, rendering, queued }
//   POST /render   -> body { composition, props, outFile? } -> { outFile, durationSec, ... }
//
// Renders run one at a time. Local media paths in props are only allowed inside MEDIA_ROOT
// and are served to the renderer from this server under /media/.
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";
import express, { NextFunction, Request, Response } from "express";
import fs from "fs";
import path from "path";

const SERVICE_ROOT = path.resolve(__dirname, "..");
const REPO_ROOT = path.resolve(SERVICE_ROOT, "..");
const HOST = process.env.VIDEO_SERVICE_HOST || "127.0.0.1";
const PORT = Number(process.env.VIDEO_SERVICE_PORT || 3123);
const OUT_DIR = path.resolve(process.env.RENDER_OUT_DIR || path.join(REPO_ROOT, "data", "renders", "video"));
const MEDIA_ROOT = path.resolve(process.env.MEDIA_ROOT || path.join(REPO_ROOT, "data", "media"));
const TOKEN = (process.env.VIDEO_SERVICE_TOKEN || "").trim();
const RENDER_TIMEOUT_MS = Number(process.env.RENDER_TIMEOUT_MS || 10 * 60 * 1000);
// Optional: use an installed Chrome instead of letting Remotion download its headless shell.
const BUNDLE_DIR = path.resolve(process.env.REMOTION_BUNDLE_DIR || path.join(SERVICE_ROOT, ".remotion", "bundle"));
const BROWSER_EXECUTABLE = (process.env.REMOTION_BROWSER_EXECUTABLE || "").trim() || null;
const COMPOSITIONS = ["Vertical916", "Square11", "Landscape169"] as const;
type CompositionId = (typeof COMPOSITIONS)[number];

let bundlePromise: Promise<string> | null = null;
let bundled = false;
let rendering = false;
let queued = 0;
let chain: Promise<unknown> = Promise.resolve();

function getBundle(): Promise<string> {
  if (!bundlePromise) {
    bundlePromise = bundle({
      entryPoint: path.join(SERVICE_ROOT, "src", "index.ts"),
      publicDir: path.join(SERVICE_ROOT, "public"),
      // Keep the webpack bundle inside the project (not the OS temp folder).
      outDir: BUNDLE_DIR,
    })
      .then((url) => {
        bundled = true;
        return url;
      })
      .catch((err) => {
        bundlePromise = null;
        throw err;
      });
  }
  return bundlePromise;
}

// Runs jobs one after another so two renders never fight over CPU and the browser.
function enqueue<T>(job: () => Promise<T>): Promise<T> {
  queued += 1;
  const run = chain.then(async () => {
    queued -= 1;
    rendering = true;
    try {
      return await job();
    } finally {
      rendering = false;
    }
  });
  chain = run.catch(() => undefined);
  return run;
}

function isInside(child: string, parent: string): boolean {
  const rel = path.relative(parent, child);
  return rel === "" || (!rel.startsWith("..") && !path.isAbsolute(rel));
}

export class BadRequest extends Error {}

// Turns a local file path into a URL served by this server. Remote URLs pass through.
// Relative paths without a folder match are left alone so they resolve against public/.
export function mapMediaSrc(src: unknown, baseUrl: string): unknown {
  if (typeof src !== "string" || !src) return src;
  if (/^(https?:|data:|blob:)/i.test(src)) return src;
  const looksAbsolute = path.isAbsolute(src) || /^[a-zA-Z]:[\\/]/.test(src);
  if (!looksAbsolute) return src;
  const abs = path.resolve(src);
  if (!isInside(abs, MEDIA_ROOT)) {
    throw new BadRequest(`Media path is outside MEDIA_ROOT: ${src}`);
  }
  if (!fs.existsSync(abs)) {
    throw new BadRequest(`Media file not found: ${src}`);
  }
  const rel = path.relative(MEDIA_ROOT, abs).split(path.sep).map(encodeURIComponent).join("/");
  return `${baseUrl}/media/${rel}`;
}

type AnyProps = Record<string, unknown>;

export function prepareProps(props: AnyProps, baseUrl: string): AnyProps {
  const out: AnyProps = { ...props };
  out.voiceoverSrc = mapMediaSrc(props.voiceoverSrc, baseUrl);
  out.logoSrc = mapMediaSrc(props.logoSrc, baseUrl);
  if (props.cameraClip && typeof props.cameraClip === "object") {
    const cam = props.cameraClip as AnyProps;
    out.cameraClip = { ...cam, src: mapMediaSrc(cam.src, baseUrl) };
  }
  if (props.music && typeof props.music === "object") {
    const music = props.music as AnyProps;
    out.music = { ...music, src: mapMediaSrc(music.src, baseUrl) };
  }
  if (Array.isArray(props.broll)) {
    out.broll = props.broll.map((clip) =>
      clip && typeof clip === "object" ? { ...(clip as AnyProps), src: mapMediaSrc((clip as AnyProps).src, baseUrl) } : clip,
    );
  }
  return out;
}

export function resolveOutFile(outFile: unknown, composition: string): string {
  const name =
    typeof outFile === "string" && outFile.trim()
      ? outFile.trim()
      : `${composition}-${new Date().toISOString().replace(/[:.]/g, "-")}.mp4`;
  const abs = path.isAbsolute(name) ? path.resolve(name) : path.resolve(OUT_DIR, name);
  if (!isInside(abs, OUT_DIR)) {
    throw new BadRequest(`outFile must be inside RENDER_OUT_DIR (${OUT_DIR})`);
  }
  if (!abs.toLowerCase().endsWith(".mp4")) {
    throw new BadRequest("outFile must end with .mp4");
  }
  return abs;
}

function requireToken(req: Request, res: Response, next: NextFunction) {
  if (!TOKEN) return next();
  const header = req.header("authorization") || "";
  if (header === `Bearer ${TOKEN}`) return next();
  res.status(401).json({ error: "Missing or wrong token" });
}

export function createApp() {
  const app = express();
  app.use(express.json({ limit: "5mb" }));
  app.use("/media", requireToken, express.static(MEDIA_ROOT, { fallthrough: false, dotfiles: "deny" }));

  app.get("/health", (_req, res) => {
    res.json({
      ok: true,
      service: "gtm-video-service",
      compositions: COMPOSITIONS,
      bundled,
      rendering,
      queued,
      outDir: OUT_DIR,
      mediaRoot: MEDIA_ROOT,
    });
  });

  app.post("/render", requireToken, async (req, res) => {
    const started = Date.now();
    try {
      const body = (req.body ?? {}) as AnyProps;
      const composition = String(body.composition || "");
      if (!COMPOSITIONS.includes(composition as CompositionId)) {
        throw new BadRequest(`Unknown composition. Use one of: ${COMPOSITIONS.join(", ")}`);
      }
      if (!body.props || typeof body.props !== "object" || Array.isArray(body.props)) {
        throw new BadRequest("props must be a JSON object");
      }
      const baseUrl = `http://${HOST === "0.0.0.0" ? "127.0.0.1" : HOST}:${PORT}`;
      const inputProps = prepareProps(body.props as AnyProps, baseUrl);
      const outFile = resolveOutFile(body.outFile, composition);
      fs.mkdirSync(path.dirname(outFile), { recursive: true });

      const result = await enqueue(async () => {
        const serveUrl = await getBundle();
        const comp = await selectComposition({
          serveUrl,
          id: composition,
          inputProps,
          browserExecutable: BROWSER_EXECUTABLE,
        });
        await renderMedia({
          composition: comp,
          serveUrl,
          codec: "h264",
          outputLocation: outFile,
          inputProps,
          overwrite: true,
          browserExecutable: BROWSER_EXECUTABLE,
          timeoutInMilliseconds: 60_000,
        });
        return comp;
      });

      res.json({
        outFile,
        durationSec: result.durationInFrames / result.fps,
        composition,
        width: result.width,
        height: result.height,
        fps: result.fps,
        renderMs: Date.now() - started,
      });
    } catch (err) {
      const status = err instanceof BadRequest ? 400 : 500;
      const message = err instanceof Error ? err.message : String(err);
      res.status(status).json({ error: message.slice(0, 2000) });
    }
  });

  return app;
}

if (require.main === module) {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.mkdirSync(MEDIA_ROOT, { recursive: true });
  const server = createApp().listen(PORT, HOST, () => {
    console.log(`gtm-video-service listening on http://${HOST}:${PORT}`);
    console.log(`  out dir:    ${OUT_DIR}`);
    console.log(`  media root: ${MEDIA_ROOT}`);
  });
  server.requestTimeout = RENDER_TIMEOUT_MS;
  server.headersTimeout = Math.min(RENDER_TIMEOUT_MS, 120_000);
}
