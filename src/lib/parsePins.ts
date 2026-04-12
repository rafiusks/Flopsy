/**
 * Extract inline pin syntax ($name=value) from a raw prompt template.
 *
 * Pin value termination: runs until the next unescaped $, {, or end-of-line.
 * Returns the cleaned prompt (with =value removed, $name preserved) and
 * the extracted pins map to send alongside the generation request.
 */

export interface ParsePinsResult {
  cleanPrompt: string;
  pins: Record<string, string>;
}

export function parsePins(text: string): ParsePinsResult {
  const pins: Record<string, string> = {};
  const re = /\$([a-z][a-z0-9_]*)=([^$\n{]*)/g;
  const cleanPrompt = text.replace(re, (_, name, value) => {
    pins[name] = value.trim();
    return `$${name}`;
  });
  return { cleanPrompt, pins };
}
