import { staticFile } from "remotion";

// http(s), data and blob URLs pass through. Anything else is treated as a file in public/.
export function resolveSrc(src: string): string {
  if (/^(https?:|data:|blob:)/i.test(src)) return src;
  return staticFile(src.replace(/^\/+/, ""));
}
