import { api } from './api.js';

export const mlApi = {
  visualSearch: file => {
    const formData = new FormData();
    formData.append("image", file);
    return api("/api/ml/visual-search", { method: "POST", body: formData, timeoutMs: 65000 });
  },
  stylist: (message, conversationId = null) => api("/api/ml/stylist", {
    method: "POST",
    body: JSON.stringify({ message, conversationId }),
    timeoutMs: 130000,
  }),
  stylistHistory: conversationId => api(`/api/ml/stylist/${encodeURIComponent(conversationId)}`),
  classify: file => {
    const formData = new FormData();
    formData.append("image", file);
    return api("/api/ml/classification/predict", {
      method: "POST",
      body: formData,
    });
  },
};
