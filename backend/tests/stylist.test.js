import test from "node:test";
import assert from "node:assert/strict";
import jwt from "jsonwebtoken";
import app from "../src/app.js";
import { db } from "../src/db/connectToDB.js";

test("stylist validates, grounds and persists owner-scoped conversations", async (t) => {
  process.env.JWT_SECRET = "stylist-test-secret";
  const originalFetch = globalThis.fetch;
  const originalExecute = db.execute;
  const rows = [];
  let upstreamMode = "success";
  let forwarded;
  let catalogueQuery;
  const catalogue = [{ id: 1, name: "Test shirt", price: "1000.00", gender: "men", color: "black", style: "Formal", category: "Shirts" }];
  db.execute = async (sql, params = []) => {
    if (sql.includes("FROM chat_history")) return [rows.filter((row) => row.user_id === params[0] && row.conversation_id === params[1]).slice().reverse()];
    if (sql.includes("FROM categories")) return [[{ name: "Shirts" }]];
    if (sql.includes("SELECT p.id, p.name")) { catalogueQuery = { sql, params }; return [catalogue]; }
    if (sql.includes("SELECT p.*, c.name")) return [[{ ...catalogue[0], category_name: "Shirts", stock_quantity: 1 }]];
    if (sql.includes("FROM product_images")) return [[{ product_id: 1, image_url: "/catalogue/test.jpg", is_primary: 1 }]];
    if (sql.includes("INSERT INTO chat_history")) {
      const [user_id, conversation_id, message, reply, product_ids] = params;
      rows.push({ user_id, conversation_id, message, reply, product_ids });
      return [{ insertId: rows.length }];
    }
    throw new Error(`Unexpected SQL: ${sql}`);
  };
  globalThis.fetch = async (url, options) => {
    if (!String(url).includes("/api/v1/stylist/reply")) return originalFetch(url, options);
    forwarded = JSON.parse(options.body);
    if (upstreamMode === "timeout") throw new DOMException("timeout", "TimeoutError");
    if (upstreamMode === "unavailable") throw new TypeError("offline");
    return new Response(JSON.stringify({ reply: "Try a formal look.", product_ids: upstreamMode === "invalid" ? [99] : [1] }), { headers: { "content-type": "application/json" } });
  };
  const server = app.listen(0, "127.0.0.1");
  await new Promise((resolve) => server.once("listening", resolve));
  t.after(async () => {
    globalThis.fetch = originalFetch;
    db.execute = originalExecute;
    await new Promise((resolve, reject) => server.close((error) => error ? reject(error) : resolve()));
  });
  const base = `http://127.0.0.1:${server.address().port}/api/ml/stylist`;
  const cookie = (id) => `token=${jwt.sign({ id, role: "user" }, process.env.JWT_SECRET)}`;
  const post = (body, user = 1) => fetch(base, { method: "POST", headers: { "content-type": "application/json", cookie: cookie(user) }, body: JSON.stringify(body) });

  assert.equal((await fetch(base, { method: "POST" })).status, 401);
  assert.equal((await post({ message: " " })).status, 400);
  assert.equal((await post({ message: "x", conversationId: "bad" })).status, 400);
  const response = await post({ message: "A formal shirt under 5000", conversationId: null });
  assert.equal(response.status, 200);
  const first = await response.json();
  assert.equal(first.products[0].id, 1);
  assert.equal(first.products[0].images[0].image_url, "/catalogue/test.jpg");
  assert.equal(forwarded.products[0].price, 1000);
  assert.deepEqual(forwarded.suggested_ids, [1]);
  assert.equal(forwarded.intent, "items");
  assert.equal(forwarded.budget, 5000);
  assert.ok(!catalogueQuery.params.includes(5000));
  assert.deepEqual(forwarded.history, []);
  assert.equal((await post({ message: "follow up", conversationId: first.conversationId }, 2)).status, 404);
  assert.equal((await fetch(`${base}/${first.conversationId}`, { headers: { cookie: cookie(2) } })).status, 404);
  assert.equal((await post({ message: "follow up", conversationId: first.conversationId })).status, 200);
  assert.equal(forwarded.history.length, 2);
  const restored = await fetch(`${base}/${first.conversationId}`, { headers: { cookie: cookie(1) } });
  assert.equal((await restored.json()).history.length, 2);
  assert.equal((await post({ message: "formal shirt under 500" })).status, 502);
  for (const [mode, status] of [["invalid", 502], ["timeout", 504], ["unavailable", 503]]) {
    upstreamMode = mode;
    assert.equal((await post({ message: "next", conversationId: first.conversationId })).status, status);
  }
  assert.equal(rows.length, 2);
});
