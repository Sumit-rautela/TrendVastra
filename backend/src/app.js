import express from "express";
import cors from "cors";
import { readFile } from "node:fs/promises";
import { resolve, sep } from "node:path";
import authRouter from "./routes/auth.router.js";
import productRouter from "./routes/product.router.js";
import orderRouter from "./routes/order.router.js";
import paymentRouter from "./routes/payment.router.js";
import analyticsRouter from "./routes/analytics.router.js";
import cartRouter from "./routes/cart.router.js";
import addressRouter from "./routes/address.router.js";
import reviewsRouter from "./routes/reviews.router.js";
import categoriesRouter from "./routes/categories.router.js";
import wishlistRouter from "./routes/wishlist.router.js";
import mlRouter from "./routes/ml.router.js";

import cookieParser from "cookie-parser";
const app = express();

app.use(cookieParser());
app.use(express.json());
app.use(express.urlencoded({ extended: true }));
app.use(express.static("public"));

// Only files listed in the internal demonstration manifest are served; the full
// DeepFashion dataset is never exposed or copied into backend/public.
app.get("/catalogue/deepfashion/:productId", async (req, res) => {
  try {
    const manifestPath = resolve(process.cwd(), "catalogue/deepfashion-demo-manifest.json");
    const manifest = JSON.parse(await readFile(manifestPath, "utf8"));
    const item = manifest.selections.find((selection) => String(selection.product_id) === req.params.productId);
    if (!item) return res.status(404).json({ message: "No permitted DeepFashion demonstration image for this product." });
    const datasetRoot = resolve(process.env.DEEPFASHION_DATASET_ROOT || resolve(process.cwd(), "../ml/data/raw/deepfashion"));
    const imagePath = resolve(datasetRoot, item.deepfashion_relative_path.split("/").join(sep));
    if (!imagePath.startsWith(`${datasetRoot}${sep}`)) return res.status(400).json({ message: "Invalid image path." });
    return res.sendFile(imagePath);
  } catch (error) { return res.status(404).json({ message: "Demonstration image unavailable." }); }
});

const localFrontendOrigins = new Set([
  "http://localhost:5173",
  "http://127.0.0.1:5173",
  ...(process.env.FRONTEND_ORIGINS || "").split(",").map((origin) => origin.trim()).filter(Boolean),
]);

const isLocalLanViteOrigin = (origin) => /^http:\/\/(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}):5173$/.test(origin);

app.use(
  cors({
    origin(origin, callback) {
      // Requests without Origin are server-to-server/health checks. Browser
      // credentials stay restricted to the local Vite dev origin or an
      // explicitly configured deployment origin.
      if (!origin || localFrontendOrigins.has(origin) || isLocalLanViteOrigin(origin)) {
        callback(null, true);
        return;
      }
      callback(new Error("CORS origin is not allowed"));
    },
    credentials: true,
  })
);

app.use("/api/auth", authRouter);
app.use("/api/products", productRouter);
app.use("/api/orders", orderRouter);
app.use("/api/payment", paymentRouter);
app.use("/api/analytics", analyticsRouter);

app.use("/api/cart", cartRouter);
app.use("/api/address", addressRouter);
app.use("/api/categories", categoriesRouter);
app.use("/api/wishlist", wishlistRouter);
app.use("/api/reviews", reviewsRouter);
app.use("/api/ml", mlRouter);

app.get("/", (req, res) => {
  res.send("Welcome to TrendVastra API");
});

export default app;
