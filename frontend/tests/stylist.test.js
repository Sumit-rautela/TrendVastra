import test from "node:test";
import assert from "node:assert/strict";
import { mlApi } from "../src/services/mlApi.js";

test("stylist sends conversation and cookie credentials", async (t) => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  let sent;
  globalThis.fetch = async (url, options) => {
    sent = { url, options };
    return new Response(JSON.stringify({ conversationId: "id", reply: "Try a shirt.", products: [] }), { headers: { "content-type": "application/json" } });
  };
  const result = await mlApi.stylist("hello", null);
  assert.match(sent.url, /\/api\/ml\/stylist$/);
  assert.equal(sent.options.credentials, "include");
  assert.deepEqual(JSON.parse(sent.options.body), { message: "hello", conversationId: null });
  assert.equal(result.reply, "Try a shirt.");
  await mlApi.stylistHistory("test-id");
  assert.match(sent.url, /\/api\/ml\/stylist\/test-id$/);
  assert.equal(sent.options.credentials, "include");
});

test("stylist exposes controlled provider errors for retry", async (t) => {
  const original = globalThis.fetch;
  t.after(() => { globalThis.fetch = original; });
  globalThis.fetch = async () => new Response(JSON.stringify({ message: "Stylist service is unavailable" }), {
    status: 503, headers: { "content-type": "application/json" },
  });
  await assert.rejects(mlApi.stylist("hello"), (error) => error.status === 503 && error.message === "Stylist service is unavailable");
});
