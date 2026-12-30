// /api/feedback: PUT ?d=<устройство> сохраняет зашифрованные оценки устройства, GET отдаёт файлы всех устройств.
// Логика и защита — в ../feedback-core.mjs. Хранилище — Netlify Blobs, доли кредита в месяц.

import { getStore } from "@netlify/blobs";
import { handleFeedback } from "../feedback-core.mjs";

export const config = { path: "/api/feedback" };

const AUTH_URL = "https://raw.githubusercontent.com/VBalik/AIBot/data/feedback-auth.json";

async function verifier() {
  const r = await fetch(AUTH_URL, { signal: AbortSignal.timeout(8000) });
  return r.ok ? (await r.json()).verifier : "";
}

export default async (request) => {
  try {
    const blobs = getStore({ name: "digest-feedback", consistency: "strong" });
    return await handleFeedback(request, {
      verifier,
      store: {
        list: async () => (await blobs.list()).blobs.map((b) => b.key),
        get: (id) => blobs.get(id, { type: "json" }),
        put: (id, blob) => blobs.setJSON(id, blob),
      },
    });
  } catch (e) {
    console.log(`feedback: ${e && e.message}`);
    return new Response('{"error":"store"}', { status: 503, headers: { "content-type": "application/json", "cache-control": "no-store" } });
  }
};
