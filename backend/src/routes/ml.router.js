import { Router } from "express";
import { isAdmin, verifyToken } from "../middlewares/auth.middleware.js";
import upload from "../middlewares/upload.middleware.js";

const mlRouter = Router();
const requestTimeoutMs = 5000;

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
