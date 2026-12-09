import test from "node:test";
import assert from "node:assert/strict";
import app from "../src/app.js";
import { db } from "../src/db/connectToDB.js";

test("visual search forwards images and resolves ranked catalogue products", async (t) => {
  const originalFetch = globalThis.fetch;
  const originalExecute = db.execute;
  const server = app.listen(0, "127.0.0.1");
  await new Promise((resolve) => server.once("listening", resolve));
  t.after(async () => {
    globalThis.fetch = originalFetch;
    db.execute = originalExecute;
    await new Promise((resolve, reject) => server.close((error) => error ? reject(error) : resolve()));
  });
  let mode = "success";
  let forwarded;
  globalThis.fetch = async (url, options) => {
    if (!String(url).includes("/api/v1/visual-search/search")) return originalFetch(url, options);
    forwarded = { url: String(url), options };
    if (mode === "timeout") throw new DOMException("timed out", "TimeoutError");
    if (mode === "unavailable") throw new TypeError("network error");
    return new Response(JSON.stringify({
      model_version: "test", index_version: "v1",
      results: [
        { product_id: 2, similarity: 0.9, rank: 1 },
        { product_id: 99, similarity: 0.8, rank: 2 },
        { product_id: 1, similarity: 0.7, rank: 3 },
      ],
    }), { status: 200, headers: { "content-type": "application/json" } });
  };
  db.execute = async (sql, params) => {
    assert.deepEqual(params, [2, 99, 1]);
    if (sql.includes("FROM products p")) return [[
      { id: 1, name: "First", price: "10.00", category_name: "Tops" },
      { id: 2, name: "Second", price: "20.00", category_name: "Tops" },
    ]];
    if (sql.includes("FROM product_images")) return [[{ product_id: 2, image_url: "/catalogue/2", is_primary: 1 }]];
    throw new Error("Unexpected query");
  };
  const base = `http://127.0.0.1:${server.address().port}`;
  const request = async (type = "image/png") => {
    const form = new FormData();
    form.append("image", new Blob(["image"], { type }), "image.png");
    return fetch(`${base}/api/ml/visual-search`, { method: "POST", body: form });
  };
  const response = await request();
  assert.equal(response.status, 200);
  const body = await response.json();
  assert.deepEqual(body.products.map((item) => item.id), [2, 1]);
  assert.deepEqual(body.products.map((item) => item.rank), [1, 3]);
  assert.equal(body.products[0].similarity, 0.9);
  assert.equal(forwarded.options.body.get("file").name, "image.png");
  assert.equal(forwarded.options.body.has("image"), false);
  assert.equal((await request("image/gif")).status, 415);
  mode = "timeout";
  assert.equal((await request()).status, 504);
  mode = "unavailable";
  assert.equal((await request()).status, 503);
  for (let i = 0; i < 26; i += 1) {
    assert.equal((await request()).status, 503);
  }
  assert.equal((await request()).status, 429);
});
