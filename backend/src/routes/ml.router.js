import { Router } from "express";
import { isAdmin, verifyToken } from "../middlewares/auth.middleware.js";
import upload from "../middlewares/upload.middleware.js";
import { db } from "../db/connectToDB.js";
import stylistRouter from "./stylist.router.js";

const mlRouter = Router();
const requestTimeoutMs = 5000;
const visualRequests = new Map();
const visualWindowMs = 60_000;
mlRouter.use("/stylist", stylistRouter);

function limitVisualSearch(req, res, next) {
  const now = Date.now();
  for (const [key, entry] of visualRequests) {
    if (entry.resetAt <= now) visualRequests.delete(key);
  }
  const key = req.ip;
  const entry = visualRequests.get(key) || { count: 0, resetAt: now + visualWindowMs };
  if (entry.count >= 30) return res.status(429).json({ message: "Too many visual searches. Please try again later." });
  if (visualRequests.size >= 10000 && !visualRequests.has(key)) {
    return res.status(503).json({ message: "Visual search is temporarily busy." });
  }
  entry.count += 1;
  visualRequests.set(key, entry);
  next();
}

mlRouter.post("/visual-search", limitVisualSearch, (req, res, next) => {
  upload.single("image")(req, res, (error) => {
    if (error) {
      return res.status(error.code === "LIMIT_FILE_SIZE" ? 413 : 400).json({
        message: error.code === "LIMIT_FILE_SIZE" ? "Image exceeds the 5 MB limit" : "Invalid image upload",
      });
    }
    next();
  });
}, async (req, res) => {
  if (!req.file) return res.status(400).json({ message: "An image file is required" });
  if (!["image/jpeg", "image/png", "image/webp"].includes(req.file.mimetype)) {
    return res.status(415).json({ message: "Only JPEG, PNG, and WebP images are allowed" });
  }
  const form = new FormData();
  form.append("file", new Blob([req.file.buffer], { type: req.file.mimetype }), req.file.originalname || "image");
  let payload;
  try {
    const serviceUrl = (process.env.ML_SERVICE_URL || "http://localhost:8000").replace(/\/+$/, "");
    const response = await fetch(`${serviceUrl}/api/v1/visual-search/search`, {
      method: "POST",
      body: form,
      signal: AbortSignal.timeout(60000),
    });
    if ([413, 415, 422].includes(response.status)) {
      return res.status(response.status).json({ message: "The uploaded image is invalid or too large" });
    }
    if (response.status === 503) return res.status(503).json({ message: "Visual search model or index is unavailable" });
    if (!response.ok) return res.status(502).json({ message: "Visual search service returned an error" });
    payload = await response.json();
  } catch (error) {
    console.error("Visual search service request failed:", error.name);
    if (error.name === "TimeoutError") return res.status(504).json({ message: "Visual search timed out" });
    return res.status(503).json({ message: "Visual search service is unavailable" });
  }
  if (!Array.isArray(payload?.results) || payload.results.length > 50 || payload.results.some(
    (item) => !item || !Number.isSafeInteger(item.product_id) || item.product_id <= 0 ||
      !Number.isFinite(item.similarity) || item.similarity < -1 || item.similarity > 1 ||
      !Number.isSafeInteger(item.rank) || item.rank <= 0
  )) {
    return res.status(502).json({ message: "Visual search service returned an invalid response" });
  }
  const ids = [...new Set(payload.results.map((item) => item.product_id))];
  if (!ids.length) return res.json({ products: [], model_version: payload.model_version, index_version: payload.index_version });
  try {
    const placeholders = ids.map(() => "?").join(",");
    const [products] = await db.execute(
      `SELECT p.*, c.name AS category_name FROM products p JOIN categories c ON c.id = p.category_id WHERE p.id IN (${placeholders})`,
      ids,
    );
    const [images] = await db.execute(
      `SELECT id, product_id, image_url, is_primary FROM product_images WHERE product_id IN (${placeholders})`,
      ids,
    );
    const byId = new Map(products.map((product) => [product.id, product]));
    const resolved = payload.results.flatMap((match) => {
      const product = byId.get(match.product_id);
      if (!product) return [];
      return [{ ...product, images: images.filter((image) => image.product_id === product.id), similarity: match.similarity, rank: match.rank }];
    });
    return res.json({ products: resolved, model_version: payload.model_version, index_version: payload.index_version });
  } catch (error) {
    console.error("Visual search product lookup failed:", error.name);
    return res.status(500).json({ message: "Could not load matching products" });
  }
});

mlRouter.get("/health", async (_req, res) => {
  const serviceUrl = (
    process.env.ML_SERVICE_URL || "http://localhost:8000"
  ).replace(/\/+$/, "");

  try {
    const response = await fetch(`${serviceUrl}/health`, {
      headers: { Accept: "application/json" },
      signal: AbortSignal.timeout(requestTimeoutMs),
    });

    if (!response.ok) {
      console.error(`ML health check returned HTTP ${response.status}`);
      return res.status(503).json({
        status: "unavailable",
        message: "ML service is unavailable",
      });
    }

    const health = await response.json();
    return res.status(200).json(health);
  } catch (error) {
    console.error("ML health check failed");
    return res.status(503).json({
      status: "unavailable",
      message: "ML service is unavailable",
    });
  }
});

mlRouter.post(
  "/classification/predict",
  verifyToken,
  isAdmin,
  upload.single("image"),
  async (req, res) => {
    if (!req.file) {
      return res.status(400).json({
        status: "error",
        message: "An image file is required",
      });
    }
    const includeAllAttributes = req.query.include_all_attributes;
    if (
      includeAllAttributes !== undefined &&
      includeAllAttributes !== "true" &&
      includeAllAttributes !== "false"
    ) {
      return res.status(400).json({
        status: "error",
        message: "include_all_attributes must be true or false",
      });
    }

    const serviceUrl = (
      process.env.ML_SERVICE_URL || "http://localhost:8000"
    ).replace(/\/+$/, "");
    const predictionUrl = new URL(
      `${serviceUrl}/api/v1/classification/predict`
    );
    if (includeAllAttributes === "true") {
      predictionUrl.searchParams.set("include_all_attributes", "true");
    }
    const formData = new FormData();
    formData.append(
      "file",
      new Blob([req.file.buffer], { type: req.file.mimetype }),
      req.file.originalname || "upload"
    );

    try {
      const response = await fetch(predictionUrl, {
        method: "POST",
        body: formData,
        signal: AbortSignal.timeout(requestTimeoutMs),
      });
      const body = await response.text();
      let payload;
      try {
        payload = JSON.parse(body);
      } catch {
        payload = {
          status: "error",
          message: "ML service returned an invalid response",
        };
      }

      if (response.status === 503) {
        return res.status(503).json({
          status: "unavailable",
          message: "Classification model is unavailable",
        });
      }
      if (response.status === 413 || response.status === 415 || response.status === 422) {
        return res.status(response.status).json(payload);
      }
      if (!response.ok) {
        return res.status(502).json({
          status: "error",
          message: "ML classification request failed",
        });
      }
      return res.status(200).json(payload);
    } catch (error) {
      if (error?.name === "TimeoutError") {
        return res.status(504).json({
          status: "timeout",
          message: "ML classification request timed out",
        });
      }
      return res.status(503).json({
        status: "unavailable",
        message: "ML classification service is unavailable",
      });
    }
  }
);

export default mlRouter;
