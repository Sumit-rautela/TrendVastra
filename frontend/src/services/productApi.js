import { api, apiConfig } from './api';

const imageUrl = (image) => image?.startsWith("/") ? `${apiConfig.baseUrl}${image}` : image;
export const normalizeProduct = (product) => ({
  ...product,
  id: String(product.id),
  price: Number(product.price),
  category: product.category_name || product.category || "Uncategorised",
  department: product.gender,
  image: imageUrl(product.images?.find((item) => item.is_primary)?.image_url || product.images?.[0]?.image_url),
  sizes: product.sizes || ["S", "M", "L", "XL"],
});
export const productApi = {
  list: async (query = {}) => { const data = await api(`/api/products?${new URLSearchParams(query)}`); return { ...data, products: (data.products || []).map(normalizeProduct) }; },
  one: async (id) => { const data = await api(`/api/products/${id}`); return { ...data, product: normalizeProduct(data.product) }; },
  recommendations: () => api('/api/products/recommendations'),
};
