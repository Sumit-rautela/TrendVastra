import test from "node:test";
import assert from "node:assert/strict";
import { mlApi } from "../src/services/mlApi.js";

test("visual search uploads image with cookie credentials and browser multipart boundary", async (t) => {
  const originalFetch = globalThis.fetch;
  t.after(() => { globalThis.fetch = originalFetch; });
  let request;
  globalThis.fetch = async (url, options) => {
    request = { url, options };
    return new Response(JSON.stringify({ products: [{ id: 2, similarity: 0.9 }] }), {
      status: 200, headers: { "content-type": "application/json" },
    });
  };
  const result = await mlApi.visualSearch(new File(["image"], "test.png", { type: "image/png" }));
  assert.match(request.url, /\/api\/ml\/visual-search$/);
  assert.equal(request.options.method, "POST");
  assert.equal(request.options.credentials, "include");
  assert.equal(request.options.body.get("image").name, "test.png");
  assert.equal(new Headers(request.options.headers).has("content-type"), false);
  assert.equal(result.products[0].similarity, 0.9);
});
