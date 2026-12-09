import test from "node:test";
import assert from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ClassificationReview, normalizeClassificationResponse } from "../src/components/admin/ClassificationReview.js";
import { mlApi } from "../src/services/mlApi.js";

const predictionResponse = {
  model_version: "test-model",
  category: { label: "Blouse", confidence: 0.825 },
  top_categories: [{ label: "Blouse", confidence: 0.825 }],
  attributes: [
    { label: "Long Sleeve", confidence: 0.91 },
    { label: "Striped", confidence: 0.735 },
  ],
  trendvastra_tags: { category: "Blouse", gender: null, color: null, style: null },
  warnings: [],
};

function renderReview(props) {
  return renderToStaticMarkup(createElement(ClassificationReview, {
    loading: false,
    error: "",
    result: null,
    hasRequested: false,
    onRetry() {},
    onCategoryChange() {},
    onAttributeChange() {},
    onRemoveAttribute() {},
    ...props,
  }));
}

function mockFetch(t, implementation) {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = implementation;
  t.after(() => {
    globalThis.fetch = originalFetch;
  });
}

test("classification posts multipart image to the existing proxy with cookie credentials only", async (t) => {
  let request;
  const requests = [];
  mockFetch(t, async (url, options) => {
    request = { url, options };
    requests.push(url);
    return new Response(JSON.stringify(predictionResponse), {
      status: 200,
      headers: { "content-type": "application/json" },
    });
  });
  const image = new File(["image bytes"], "blouse.png", { type: "image/png" });

  const result = await mlApi.classify(image);

  assert.equal(result.category.label, "Blouse");
  assert.match(request.url, /\/api\/ml\/classification\/predict$/);
  assert.equal(request.options.method, "POST");
  assert.equal(request.options.credentials, "include");
  assert.equal(request.options.body.get("image").name, "blouse.png");
  assert.equal(new Headers(request.options.headers).has("Content-Type"), false);
  assert.equal(new Headers(request.options.headers).has("Authorization"), false);
  assert.equal(requests.length, 1);
  assert.equal(requests.some((url) => url.includes("/api/products")), false);
});

test("renders classifier category and attribute labels with confidence scores as editable suggestions", async (t) => {
  mockFetch(t, async () => new Response(JSON.stringify(predictionResponse), {
    status: 200,
    headers: { "content-type": "application/json" },
  }));
  const response = await mlApi.classify(new File(["image bytes"], "blouse.png", { type: "image/png" }));
  const result = normalizeClassificationResponse(response);
  const markup = renderReview({ result, hasRequested: true });

  assert.match(markup, /value="Blouse"/);
  assert.match(markup, /82\.5% confidence/);
  assert.match(markup, /value="Long Sleeve"/);
  assert.match(markup, /91\.0% confidence/);
  assert.match(markup, /value="Striped"/);
  assert.match(markup, /73\.5% confidence/);
  assert.match(markup, /Predictions are suggestions only\. Nothing is saved\./);
});

test("renders loading, API error, empty, and partial prediction states", async (t) => {
  const loadingMarkup = renderReview({ loading: true });
  assert.match(loadingMarkup, /role="status"/);
  assert.match(loadingMarkup, /Classifying image/);

  mockFetch(t, async () => new Response(
    JSON.stringify({ message: "Classification model is unavailable" }),
    { status: 503, headers: { "content-type": "application/json" } },
  ));
  let apiError;
  await assert.rejects(
    mlApi.classify(new File(["image bytes"], "blouse.png", { type: "image/png" })),
    (error) => {
      apiError = error;
      return error.status === 503;
    },
  );
  const errorMarkup = renderReview({ error: apiError.message });
  assert.match(errorMarkup, /role="alert"/);
  assert.match(errorMarkup, /Classification model is unavailable/);

  const empty = normalizeClassificationResponse({});
  const emptyMarkup = renderReview({ result: empty, hasRequested: true });
  assert.match(emptyMarkup, /No category prediction was returned/);
  assert.match(emptyMarkup, /No attribute predictions were returned/);

  const partial = normalizeClassificationResponse({
    category: { label: "Blouse", confidence: 0.825 },
  });
  const partialMarkup = renderReview({ result: partial, hasRequested: true });
  assert.match(partialMarkup, /value="Blouse"/);
  assert.match(partialMarkup, /No attribute predictions were returned/);

  const attributesOnly = normalizeClassificationResponse({
    attributes: [{ label: "Long Sleeve", confidence: 0.91 }],
  });
  const attributesOnlyMarkup = renderReview({ result: attributesOnly, hasRequested: true });
  assert.match(attributesOnlyMarkup, /No category prediction was returned/);
  assert.match(attributesOnlyMarkup, /value="Long Sleeve"/);
});
