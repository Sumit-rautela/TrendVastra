import test from "node:test";
import assert from "node:assert/strict";
import { addCompareId, clearCompareIds, COMPARE_LIMIT, removeCompareId, sanitizeCompareIds } from "../src/context/compareState.js";

const knownIds = new Set(["linen-set", "silk-dress", "cargo", "blazer"]);

test("allows selecting two and three distinct catalogue products", () => {
  const first = addCompareId([], "linen-set", knownIds);
  const second = addCompareId(first.ids, "silk-dress", knownIds);
  const third = addCompareId(second.ids, "cargo", knownIds);
  assert.equal(first.result, "added");
  assert.equal(second.result, "added");
  assert.deepEqual(third.ids, ["linen-set", "silk-dress", "cargo"]);
  assert.equal(third.ids.length, COMPARE_LIMIT);
});

test("prevents a duplicate product", () => {
  const result = addCompareId(["linen-set"], "linen-set", knownIds);
  assert.equal(result.result, "duplicate");
  assert.deepEqual(result.ids, ["linen-set"]);
});

test("rejects a fourth product without changing the selection", () => {
  const current = ["linen-set", "silk-dress", "cargo"];
  const result = addCompareId(current, "blazer", knownIds);
  assert.equal(result.result, "limit");
  assert.deepEqual(result.ids, current);
});

test("removes one selection and permits clearing all selections", () => {
  const remaining = removeCompareId(["linen-set", "silk-dress", "cargo"], "silk-dress");
  assert.deepEqual(remaining, ["linen-set", "cargo"]);
  assert.deepEqual(clearCompareIds(), []);
});

test("restores only known unique product IDs and respects the limit", () => {
  assert.deepEqual(sanitizeCompareIds(["linen-set", "removed-product", "linen-set", "silk-dress", "cargo", "blazer"], knownIds), ["linen-set", "silk-dress", "cargo"]);
  assert.deepEqual(sanitizeCompareIds({ invalid: true }, knownIds), []);
});
