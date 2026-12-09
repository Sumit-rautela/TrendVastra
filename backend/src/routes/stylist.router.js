import { Router } from "express";
import { randomUUID } from "node:crypto";
import { db } from "../db/connectToDB.js";
import { verifyToken } from "../middlewares/auth.middleware.js";
import { parsePreferences, planRecommendation } from "../utils/stylistPlanner.js";

const router = Router();
const requests = new Map();
const activeConversations = new Set();
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function rateLimit(req, res, next) {
  const now = Date.now();
  for (const [key, entry] of requests) if (entry.resetAt <= now) requests.delete(key);
  const key = String(req.user.id);
  const entry = requests.get(key) || { count: 0, resetAt: now + 60_000 };
  if (entry.count >= 20) return res.status(429).json({ message: "Too many stylist requests. Please try again later." });
  if (requests.size >= 10000 && !requests.has(key)) return res.status(503).json({ message: "Stylist is temporarily busy." });
  entry.count += 1;
  requests.set(key, entry);
  next();
}

function productIds(value) {
  if (Array.isArray(value)) return value;
  if (value == null) return [];
  if (typeof value === "string") {
    const parsed = JSON.parse(value);
    if (Array.isArray(parsed)) return parsed;
  }
  throw new Error("Invalid stored stylist product IDs");
}

async function loadHistory(userId, conversationId) {
  const [rows] = await db.execute(
    "SELECT id, message, reply, product_ids FROM chat_history WHERE user_id = ? AND conversation_id = ? ORDER BY id DESC LIMIT 8",
    [userId, conversationId],
  );
  return rows.reverse();
}

async function retrieveProducts(message, history) {
  const prefs = parsePreferences(message, history);
  const lastIds = history.length ? productIds(history[history.length - 1].product_ids).filter(Number.isSafeInteger) : [];
  const params = [];
  const where = ["p.stock_quantity > 0"];
  if (prefs.gender) { where.push("(p.gender = ? OR p.gender = 'unisex')"); params.push(prefs.gender); }
  const [categories] = await db.execute("SELECT name FROM categories ORDER BY name");
  const [rows] = await db.execute(
    `SELECT p.id, p.name, p.price, p.gender, p.color, p.style, c.name AS category
     FROM products p JOIN categories c ON c.id = p.category_id
     WHERE ${where.join(" AND ")} ORDER BY p.price ASC, p.id ASC LIMIT 500`,
    params,
  );
  const pool = rows.map((row) => ({ ...row, price: Number(row.price) }));
  let previous = [];
  if (lastIds.length) {
    const [old] = await db.execute(
      `SELECT p.id, p.name, p.price, p.gender, p.color, p.style, c.name AS category
       FROM products p JOIN categories c ON c.id = p.category_id WHERE p.id IN (${lastIds.map(() => "?").join(",")})`,
      lastIds,
    );
    previous = old.map((row) => ({ ...row, price: Number(row.price) }));
  }
  const plan = planRecommendation({
    message, pool, previous, categories: categories.map((category) => category.name),
    history: history.map((row) => ({ message: row.message, productIds: productIds(row.product_ids).filter(Number.isSafeInteger) })),
  });
  return { ...plan, ids: plan.products.map((product) => product.id) };
}

async function resolveProducts(ids) {
  if (!ids.length) return [];
  const placeholders = ids.map(() => "?").join(",");
  const [rows] = await db.execute(
    `SELECT p.*, c.name AS category_name FROM products p JOIN categories c ON c.id = p.category_id WHERE p.id IN (${placeholders}) AND p.stock_quantity > 0`,
    ids,
  );
  const [images] = await db.execute(
    `SELECT id, product_id, image_url, is_primary FROM product_images WHERE product_id IN (${placeholders})`,
    ids,
  );
  const byId = new Map(rows.map((row) => [row.id, row]));
  return ids.flatMap((id) => {
    const product = byId.get(id);
    return product ? [{ ...product, images: images.filter((image) => image.product_id === id) }] : [];
  });
}

router.use(verifyToken);

router.get("/:conversationId", async (req, res) => {
  if (!uuidPattern.test(req.params.conversationId)) return res.status(400).json({ message: "Invalid conversation ID" });
  try {
    const history = await loadHistory(req.user.id, req.params.conversationId);
    if (!history.length) return res.status(404).json({ message: "Conversation not found" });
    const turnIds = history.map((row) => productIds(row.product_ids).filter(Number.isSafeInteger));
    const resolved = new Map((await resolveProducts([...new Set(turnIds.flat())])).map((product) => [product.id, product]));
    const turns = history.map(({ message, reply }, index) => ({ message, reply, products: turnIds[index].flatMap((id) => resolved.get(id) || []) }));
    const products = turns[turns.length - 1].products;
    return res.json({ conversationId: req.params.conversationId, history: turns, products });
  } catch (error) {
    console.error("Stylist conversation lookup failed:", error.code || error.name);
    return res.status(500).json({ message: "Could not load conversation" });
  }
});

router.post("/", rateLimit, async (req, res) => {
  const { message, conversationId } = req.body || {};
  if (typeof message !== "string" || !message.trim() || message.length > 2000) {
    return res.status(400).json({ message: "Message must contain 1 to 2000 characters" });
  }
  if (conversationId != null && (typeof conversationId !== "string" || !uuidPattern.test(conversationId))) {
    return res.status(400).json({ message: "Invalid conversation ID" });
  }
  const id = conversationId || randomUUID();
  const lockKey = `${req.user.id}:${id}`;
  if (activeConversations.has(lockKey)) return res.status(409).json({ message: "A response is already in progress for this conversation" });
  activeConversations.add(lockKey);
  try {
    const history = conversationId ? await loadHistory(req.user.id, id) : [];
    if (conversationId && !history.length) return res.status(404).json({ message: "Conversation not found" });
    const context = await retrieveProducts(message.trim(), history);
    let response;
    try {
      const base = (process.env.ML_SERVICE_URL || "http://localhost:8000").replace(/\/+$/, "");
      response = await fetch(`${base}/api/v1/stylist/reply`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          message: message.trim(),
          history: history.flatMap((row) => [{ role: "user", content: row.message }, { role: "assistant", content: row.reply }]),
          products: context.products,
          suggested_ids: context.ids,
          intent: context.intent,
          notes: context.notes,
          brief: context.brief,
          budget: context.budget,
        }),
        signal: AbortSignal.timeout(125000),
      });
    } catch (error) {
      console.error("Stylist ML request failed:", error.name);
      return res.status(error.name === "TimeoutError" ? 504 : 503).json({ message: error.name === "TimeoutError" ? "Stylist response timed out" : "Stylist service is unavailable" });
    }
    if (!response.ok) {
      const status = [503, 504].includes(response.status) ? response.status : 502;
      return res.status(status).json({ message: status === 504 ? "Stylist response timed out" : "Stylist provider is unavailable or returned an invalid response" });
    }
    let result;
    try { result = await response.json(); } catch { return res.status(502).json({ message: "Stylist returned an invalid response" }); }
    const allowed = new Map(context.products.map((product) => [product.id, product]));
    if (typeof result?.reply !== "string" || !result.reply.trim() || result.reply.length > 2000 ||
        !Array.isArray(result.product_ids) || result.product_ids.length > 8 ||
        result.product_ids.some((productId) => !Number.isSafeInteger(productId) || !allowed.has(productId)) ||
        new Set(result.product_ids).size !== result.product_ids.length) {
      return res.status(502).json({ message: "Stylist returned an invalid response" });
    }
    const products = await resolveProducts(result.product_ids);
    const total = (list) => list.reduce((sum, product) => sum + Math.round(Number(product.price) * 100), 0);
    const overBudget = context.budget != null && (context.budgetMode === "each"
      ? products.some((product) => Math.round(Number(product.price) * 100) > Math.round(context.budget * 100))
      : total(products) > Math.round(context.budget * 100));
    if (products.length !== result.product_ids.length ||
        products.some((product) => Number(product.price) !== allowed.get(product.id).price) || overBudget) {
      return res.status(502).json({ message: "Stylist recommendations could not be verified. Please try again." });
    }
    await db.execute(
      "INSERT INTO chat_history (user_id, conversation_id, message, reply, product_ids) VALUES (?, ?, ?, ?, ?)",
      [req.user.id, id, message.trim(), result.reply.trim(), JSON.stringify(products.map((product) => product.id))],
    );
    return res.json({ conversationId: id, reply: result.reply.trim(), products });
  } catch (error) {
    console.error("Stylist request failed:", error.code || error.name);
    return res.status(500).json({ message: "Unable to process the stylist request" });
  } finally {
    activeConversations.delete(lockKey);
  }
});

export default router;
