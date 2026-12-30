// Приём зашифрованных оценок (netlify/feedback-core.mjs и функция /api/feedback): node tests/test_feedback.mjs
import assert from "node:assert/strict";
import { handleFeedback, sha256hex, MAX_BYTES, MAX_DEVICES } from "../netlify/feedback-core.mjs";

const pass = "ab".repeat(32);
const verifier = await sha256hex(pass);
const files = new Map();
const store = { list: async () => [...files.keys()], get: async (id) => files.get(id) || null, put: async (id, b) => { files.set(id, b); } };
const call = (method, { q = "", auth = `Bearer ${pass}`, body, v = verifier } = {}) =>
  handleFeedback(new Request(`https://x/api/feedback${q}`, { method, body, headers: auth ? { authorization: auth } : {} }),
    { store, verifier: async () => v });
const blob = JSON.stringify({ iv: "AAAA", ct: "BBBB", extra: "нет" });

assert.equal((await call("GET", { auth: "" })).status, 401);
assert.equal((await call("GET", { auth: `Bearer ${verifier}` })).status, 403, "сам опубликованный хэш — не пропуск");
assert.equal((await call("PUT", { q: "?d=d-aaaa1", body: blob, auth: `Bearer ${"cd".repeat(32)}` })).status, 403);
assert.equal(files.size, 0);
assert.equal((await call("GET", { v: "" })).status, 503, "хэша ещё нет — никого не пускать");
assert.equal((await call("PUT", { q: "?d=../x", body: blob })).status, 400);
assert.equal((await call("PUT", { q: "?d=d-aaaa1", body: "{}" })).status, 400);
assert.equal((await call("PUT", { q: "?d=d-aaaa1", body: "x".repeat(MAX_BYTES + 1) })).status, 413);
assert.equal((await call("PUT", { q: "?d=d-aaaa1", body: blob })).status, 200);
const r = await call("GET");
assert.equal(r.headers.get("cache-control"), "no-store");
assert.deepEqual(await r.json(), { devices: { "d-aaaa1": { iv: "AAAA", ct: "BBBB" } } });
assert.equal((await call("DELETE")).status, 405);
for (let i = 0; files.size < MAX_DEVICES; i++) files.set(`d-fill${i}`, { iv: "AAAA", ct: "BBBB" });
assert.equal((await call("PUT", { q: "?d=d-newone", body: blob })).status, 409);
assert.equal((await call("PUT", { q: "?d=d-aaaa1", body: blob })).status, 200, "своё устройство обновляется и при полном списке");

const fn = (await import("../netlify/functions/feedback.mjs")).default;
assert.equal((await fn(new Request("https://x/api/feedback"))).status, 503);  // не на Netlify — хранилища нет
console.log("ОЦЕНКИ ЧЕРЕЗ САЙТ: ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ");
