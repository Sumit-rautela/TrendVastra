import test from "node:test";
import assert from "node:assert/strict";
import { api } from "../src/services/api.js";

function mockFetch(t, implementation) {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = implementation;
  t.after(() => {
    globalThis.fetch = originalFetch;
  });
}

test("session validation sends the HTTP-only cookie without a bearer token", async (t) => {
  let request;
  mockFetch(t, async (url, options) => {
    request = { url, options };
    return new Response(JSON.stringify({ user: { id: 7, role: "admin" } }), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  });

  const response = await api("/api/auth/get-me", {
    invalidateSessionOnUnauthorized: false,
  });

  assert.equal(response.user.role, "admin");
  assert.match(request.url, /\/api\/auth\/get-me$/);
  assert.equal(request.options.credentials, "include");
  assert.equal(new Headers(request.options.headers).has("Authorization"), false);
});

test("session validation handles an absent cookie without triggering stale-session events", async (t) => {
  let invalidationEvents = 0;
  const originalWindow = globalThis.window;
  globalThis.window = {
    dispatchEvent() {
      invalidationEvents += 1;
    },
  };
  t.after(() => {
    if (originalWindow === undefined) delete globalThis.window;
    else globalThis.window = originalWindow;
  });
  mockFetch(t, async () => new Response(
    JSON.stringify({ message: "Not Authenticated" }),
    { status: 401, headers: { "content-type": "application/json" } },
  ));

  await assert.rejects(
    api("/api/auth/get-me", { invalidateSessionOnUnauthorized: false }),
    (error) => error.status === 401,
  );
  assert.equal(invalidationEvents, 0);
});
