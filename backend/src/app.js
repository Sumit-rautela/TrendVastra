import express from "express";
import cors from "cors";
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

app.use(
  cors({
    origin: "http://localhost:5173",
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
