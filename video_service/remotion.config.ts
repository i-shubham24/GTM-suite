// Remotion CLI settings (used by `npx remotion studio` and `npx remotion render`).
// The HTTP render server in src/server.ts sets its own options in code.
import { Config } from "@remotion/cli/config";

Config.setVideoImageFormat("jpeg");
Config.setOverwriteOutput(true);
Config.setConcurrency(2);
