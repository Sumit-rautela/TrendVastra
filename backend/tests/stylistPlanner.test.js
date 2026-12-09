import test from "node:test";
import assert from "node:assert/strict";
import { planRecommendation } from "../src/utils/stylistPlanner.js";

const item = (id, category, price, style, color = "Cream", gender = "women") => ({ id, name: `Item ${id}`, category, price, style, color, gender });
const pool = [
  item(1, "T-shirts", 1300, "Casual"), item(2, "T-shirts", 1500, "Formal"), item(3, "Shirts", 2500, "Formal"),
  item(4, "Dresses", 4100, "Formal"), item(5, "Jeans", 4800, "Casual", "Charcoal"), item(6, "Trousers", 5600, "Formal"),
  item(7, "Trousers", 5900, "Casual"), item(8, "Footwear", 7400, "Formal", "Cream", "unisex"), item(9, "Jackets", 6500, "Casual"),
];
const categories = ["Dresses", "Footwear", "Jackets", "Jeans", "Shirts", "T-shirts", "Trousers"];
const plan = (message, extra = {}) => planRecommendation({ message, pool, categories, ...extra });
const total = (result) => result.products.reduce((sum, product) => sum + product.price, 0);

test("budget outfits stay within the total and state honest limitations", () => {
  const result = plan("Suggest a smart-casual outfit for a college farewell under ₹5,000.");
  assert.deepEqual(result.products.map((p) => p.id), [4]);
  assert.ok(total(result) <= 5000);
  assert.match(result.notes.join(" "), /footwear.*₹7,400/);
});

test("cheaper requests return strictly cheaper items in the same category and skip previous ones", () => {
  const previous = [pool[3]];
  const result = plan("Can you suggest a cheaper alternative?", { previous, history: [{ message: "formal dress", productIds: [4] }] });
  assert.equal(result.intent, "cheaper");
  assert.deepEqual(result.products, []);
  assert.match(result.notes[0], /cheaper dresses alternative/);
  const jeans = plan("something cheaper", { previous: [pool[5]], history: [{ message: "trousers", productIds: [6] }] });
  assert.deepEqual(jeans.products.map((p) => p.id), []);
  const shirt = plan("something cheaper please", { previous: [pool[2]], history: [{ message: "shirt", productIds: [3] }] });
  assert.ok(shirt.products.every((p) => p.category === "Shirts" && p.price < 2500));
  const tee = plan("cheaper alternative", { previous: [pool[1]], history: [{ message: "tee", productIds: [2] }] });
  assert.deepEqual(tee.products.map((p) => p.id), [1]);
});

test("owned garments are complemented rather than repeated, with colour coordination", () => {
  const result = plan("Suggest an outfit using a black shirt");
  assert.ok(result.products.length > 0);
  assert.ok(result.products.every((p) => !["Shirts", "T-shirts", "Tops"].includes(p.category)));
  const trousers = plan("What trousers go well with a black shirt?");
  assert.ok(trousers.products.every((p) => p.category === "Trousers"));
  assert.equal(trousers.budgetMode, "each");
});

test("unavailable colours, garments and advice-only questions do not return products", () => {
  assert.match(plan("Show me a red jacket").notes[0], /no red items/);
  assert.match(plan("I want a leather bag").notes[0], /doesn't include bag/);
  const advice = plan("Which colours go with navy?");
  assert.equal(advice.intent, "advice");
  assert.equal(advice.expectsProducts, false);
});

test("references to a previously recommended item anchor on it", () => {
  const shoes = plan("What shoes would go well with that?", { previous: [pool[2], pool[7]], history: [{ message: "formal", productIds: [3, 8] }] });
  assert.ok(shoes.products.length > 0 && shoes.products.every((p) => p.category === "Footwear"));
  assert.equal(plan("outfit using a black shirt").products.some((p) => p.category === "Dresses"), false);
  const result = plan("What goes well with the shirt you suggested?", { previous: [pool[2]], history: [{ message: "formal", productIds: [3] }] });
  assert.ok(result.products.length > 0);
  assert.ok(result.products.every((p) => p.category !== "Shirts"));
});
