import test from "node:test";
import assert from "node:assert/strict";
import { JSDOM } from "jsdom";
import { createServer } from "vite";

test("stylist renders loading, error, retry and real product cards", async (t) => {
  const dom = new JSDOM("<!doctype html><html><body><div id='root'></div></body></html>", { url: "http://localhost:5173/ai-stylist" });
  const previous = { window: globalThis.window, document: globalThis.document, navigator: globalThis.navigator, fetch: globalThis.fetch };
  globalThis.window = dom.window;
  globalThis.document = dom.window.document;
  Object.defineProperty(globalThis, "navigator", { value: dom.window.navigator, configurable: true });
  globalThis.localStorage = dom.window.localStorage;
  globalThis.sessionStorage = dom.window.sessionStorage;
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  const { default: React, act } = await import("react");
  const { createRoot } = await import("react-dom/client");
  const { MemoryRouter } = await import("react-router-dom");
  const vite = await createServer({ server: { middlewareMode: true }, appType: "custom" });
  const { AIStylist } = await vite.ssrLoadModule("/src/pages/StorePages.jsx");
  const { AuthProvider } = await vite.ssrLoadModule("/src/context/AuthContext.jsx");
  const { CartProvider } = await vite.ssrLoadModule("/src/context/CartContext.jsx");
  const { WishlistProvider } = await vite.ssrLoadModule("/src/context/WishlistContext.jsx");
  const { CompareProvider } = await vite.ssrLoadModule("/src/context/CompareContext.jsx");
  const pending = [];
  globalThis.fetch = async (url) => {
    if (String(url).endsWith("/api/auth/get-me")) {
      return new Response(JSON.stringify({ user: { id: 12, name: "Test", role: "user" } }), { headers: { "content-type": "application/json" } });
    }
    if (String(url).endsWith("/api/ml/stylist")) return new Promise((resolve) => pending.push(resolve));
    throw new Error(`Unexpected request: ${url}`);
  };
  const root = createRoot(document.getElementById("root"));
  t.after(async () => {
    await act(async () => root.unmount());
    await vite.close();
    dom.window.close();
    globalThis.window = previous.window;
    globalThis.document = previous.document;
    Object.defineProperty(globalThis, "navigator", { value: previous.navigator, configurable: true });
    globalThis.fetch = previous.fetch;
    delete globalThis.localStorage;
    delete globalThis.sessionStorage;
    delete globalThis.IS_REACT_ACT_ENVIRONMENT;
  });
  const element = React.createElement(MemoryRouter, null,
    React.createElement(AuthProvider, null,
      React.createElement(CartProvider, null,
        React.createElement(WishlistProvider, null,
          React.createElement(CompareProvider, null, React.createElement(AIStylist))))));
  await act(async () => { root.render(element); });
  const input = document.querySelector("textarea");
  assert.ok(input, "authenticated chat is shown");
  const setValue = Object.getOwnPropertyDescriptor(dom.window.HTMLTextAreaElement.prototype, "value").set;
  await act(async () => {
    setValue.call(input, "Recommend a shirt");
    input.dispatchEvent(new dom.window.Event("input", { bubbles: true }));
  });
  await act(async () => document.querySelector(".chat-card form").dispatchEvent(new dom.window.Event("submit", { bubbles: true, cancelable: true })));
  assert.match(document.querySelector(".chat-card").textContent, /thinking/i);
  assert.equal(pending.length, 1);
  await act(async () => pending.shift()(new Response(JSON.stringify({ message: "Stylist unavailable" }), { status: 503, headers: { "content-type": "application/json" } })));
  assert.match(document.querySelector("[role=alert]").textContent, /Stylist unavailable/);
  assert.equal(input.value, "Recommend a shirt");
  await act(async () => document.querySelector(".api-retry").click());
  assert.equal(pending.length, 1);
  await act(async () => pending.shift()(new Response(JSON.stringify({
    conversationId: "test-conversation", reply: "Pair it with trousers.",
    products: [{ id: 7, name: "Test shirt", price: "2349.00", category_name: "Shirts", images: [{ image_url: "/catalogue/test", is_primary: 1 }] }],
  }), { headers: { "content-type": "application/json" } })));
  assert.match(document.querySelector(".chat-card").textContent, /Pair it with trousers/);
  assert.equal(document.querySelectorAll(".chat-message.user").length, 1);
  assert.equal(document.querySelector(".product-card a").getAttribute("href"), "/products/7");
  assert.match(document.querySelector(".product-card").textContent, /Test shirt/);
  assert.match(document.querySelector(".product-card").textContent, /2,349/);
  await act(async () => {
    setValue.call(input, "Anything cheaper?");
    input.dispatchEvent(new dom.window.Event("input", { bubbles: true }));
    document.querySelector(".chat-card form").dispatchEvent(new dom.window.Event("submit", { bubbles: true, cancelable: true }));
  });
  await act(async () => pending.shift()(new Response(JSON.stringify({
    conversationId: "test-conversation", reply: "No matching product is available.", products: [],
  }), { headers: { "content-type": "application/json" } })));
  assert.match(document.querySelector(".chat-card").textContent, /No matching product/);
  const turns = document.querySelectorAll(".chat-turn.ai");
  assert.equal(turns[0].querySelectorAll(".product-card").length, 1);
  assert.equal(turns[turns.length - 1].querySelectorAll(".product-card").length, 0);
});
