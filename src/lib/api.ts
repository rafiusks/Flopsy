/**
 * Compatibility API facade for legacy callers.
 *
 * New code should import domain clients from `./apiClients/*` and shared
 * response types from `./apiTypes`.
 */

import { chatClient } from "./apiClients/chatClient";
import { galleryClient } from "./apiClients/galleryClient";
import { generationClient } from "./apiClients/generationClient";
import { libraryClient } from "./apiClients/libraryClient";
import { modelClient } from "./apiClients/modelClient";
import { postprocessClient } from "./apiClients/postprocessClient";
import { queueClient } from "./apiClients/queueClient";
import { systemClient } from "./apiClients/systemClient";

export { BASE_URL, WS_BASE_URL } from "./apiRequest";
export type * from "./apiTypes";

export const api = {
  ...systemClient,
  ...generationClient,
  ...modelClient,

  // ── Upscale / Face Restore / Enhance ─────────────────────
  ...postprocessClient,

  // ── Queue ────────────────────────────────────────────────
  ...queueClient,

  // ── Gallery ───────────────────────────────────────────────
  ...galleryClient,

  // ── Library ───────────────────────────────────────────────────
  library: libraryClient,

  // ── Chat ──────────────────────────────────────────────────────
  chat: chatClient,
};
