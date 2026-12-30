// Оценки и чтение Валерия с его устройств (30.12.2026: он выбрал «через сайт, без токенов»).
// Каждое устройство хранит здесь один файл, зашифрованный ключом дайджеста (AES-GCM, ключ из пароля):
// сайт содержимого не видит. Сборщик (digest/feedback.py) и другие устройства забирают файлы и расшифровывают.
//
// Доступ — по пропуску: sha256(ключ + "aibot-feedback") в Authorization: Bearer. Его может вычислить только тот,
// кто знает пароль. Для сверки сборщик публикует в ветке data хэш пропуска (feedback-auth.json): из хэша
// ни пропуск, ни ключ не восстановить. Поэтому на сайте нет ни секретов, ни переменных окружения.

export const MAX_BYTES = 1_500_000;  // файл устройства: сжатые оценки за годы занимают доли этого
export const MAX_DEVICES = 30;
const DEVICE_RE = /^d-[0-9a-z]{4,32}$/;
const B64_RE = /^[A-Za-z0-9+/]+={0,2}$/;

const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

export async function sha256hex(text) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** store: { list(): string[], get(id): object|null, put(id, blob) }; verifier(): Promise<string> — хэш пропуска. */
export async function handleFeedback(request, { store, verifier }) {
  if (request.method !== "GET" && request.method !== "PUT") return json({ error: "method" }, 405);
  const pass = /^Bearer ([0-9a-f]{64})$/.exec(request.headers.get("authorization") || "");
  if (!pass) return json({ error: "auth" }, 401);
  const expected = await verifier();
  if (!/^[0-9a-f]{64}$/.test(expected || "")) return json({ error: "verifier" }, 503);
  if ((await sha256hex(pass[1])) !== expected) return json({ error: "auth" }, 403);

  if (request.method === "GET") {
    const devices = {};
    await Promise.all((await store.list()).map(async (id) => {
      const blob = await store.get(id);
      if (blob) devices[id] = blob;
    }));
    return json({ devices });
  }
  const id = new URL(request.url).searchParams.get("d") || "";
  if (!DEVICE_RE.test(id)) return json({ error: "device" }, 400);
  if (Number(request.headers.get("content-length") || 0) > MAX_BYTES) return json({ error: "size" }, 413);
  const text = await request.text();
  if (text.length > MAX_BYTES) return json({ error: "size" }, 413);
  let blob = null;
  try { blob = JSON.parse(text); } catch {}
  if (!blob || typeof blob.iv !== "string" || typeof blob.ct !== "string" || !B64_RE.test(blob.iv) || !B64_RE.test(blob.ct))
    return json({ error: "format" }, 400);
  const ids = await store.list();
  if (!ids.includes(id) && ids.length >= MAX_DEVICES) return json({ error: "devices" }, 409);
  await store.put(id, { iv: blob.iv, ct: blob.ct });
  return json({ ok: true });
}
