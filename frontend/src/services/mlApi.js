import { api } from './api.js';

export const mlApi = {
  visualSearch: file => {
    const formData = new FormData();
    formData.append("image", file);
    return api("/api/ml/visual-search", { method: "POST", body: formData });
  },
  stylist: prompt => api("/api/ml/stylist", {
    method: "POST",
    body: JSON.stringify({ prompt }),
  }),
  classify: file => {
    const formData = new FormData();
    formData.append("image", file);
    return api("/api/ml/classification/predict", {
      method: "POST",
      body: formData,
    });
  },
};
