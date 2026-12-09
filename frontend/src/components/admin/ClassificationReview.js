import { createElement as h } from "react";

function predictionConfidence(confidence) {
  return Number.isFinite(confidence) && confidence >= 0 && confidence <= 1
    ? `${(confidence * 100).toFixed(1)}% confidence`
    : null;
}

function normalizePrediction(prediction) {
  if (!prediction || typeof prediction.label !== "string" || !prediction.label.trim()) {
    return null;
  }
  return {
    label: prediction.label,
    confidence: Number.isFinite(prediction.confidence) ? prediction.confidence : null,
  };
}

export function normalizeClassificationResponse(response) {
  return {
    category: normalizePrediction(response?.category),
    attributes: Array.isArray(response?.attributes)
      ? response.attributes.map(normalizePrediction).filter(Boolean)
      : [],
  };
}

function confidenceText(confidence) {
  const text = predictionConfidence(confidence);
  return text ? h("span", { className: "muted" }, text) : null;
}

export function ClassificationReview({
  loading,
  error,
  result,
  hasRequested,
  onRetry,
  onCategoryChange,
  onAttributeChange,
  onRemoveAttribute,
}) {
  const attributes = Array.isArray(result?.attributes) ? result.attributes : [];

  return h(
    "div",
    { className: "checkout-card", "aria-busy": loading },
    h("h2", null, "2. Review classification suggestions"),
    loading && h("div", { className: "api-state api-state-loading", role: "status" }, "Classifying image…"),
    error && h(
      "section",
      { className: "api-state api-state-error compact", role: "alert" },
      h("strong", null, "Classification failed"),
      h("p", null, error),
      h("button", { type: "button", className: "api-retry", onClick: onRetry }, "Try again"),
    ),
    !loading && !error && !hasRequested && h(
      "p",
      { className: "muted" },
      "Upload a product image to request category and attribute suggestions.",
    ),
    !loading && !error && hasRequested && !result?.category && h(
      "p",
      { className: "muted" },
      "No category prediction was returned.",
    ),
    !loading && !error && result?.category && h(
      "label",
      { className: "tag-field" },
      "Category",
      h(
        "div",
        { className: "tag-edit" },
        h("input", {
          "aria-label": "Suggested category",
          value: result.category.label,
          onChange: (event) => onCategoryChange(event.target.value),
        }),
        confidenceText(result.category.confidence),
      ),
    ),
    !loading && !error && hasRequested && attributes.length === 0 && h(
      "p",
      { className: "muted" },
      "No attribute predictions were returned.",
    ),
    !loading && !error && attributes.map((attribute, index) => h(
      "label",
      { className: "tag-field", key: `${attribute.label}-${index}` },
      `Attribute ${index + 1}`,
      h(
        "div",
        { className: "tag-edit" },
        h("input", {
          "aria-label": `Suggested attribute ${index + 1}`,
          value: attribute.label,
          onChange: (event) => onAttributeChange(index, event.target.value),
        }),
        confidenceText(attribute.confidence),
        h(
          "button",
          {
            type: "button",
            className: "remove",
            onClick: () => onRemoveAttribute(index),
            "aria-label": `Remove suggested attribute ${attribute.label}`,
          },
          "Remove",
        ),
      ),
    )),
    h("p", { className: "muted" }, "Predictions are suggestions only. Nothing is saved."),
  );
}
