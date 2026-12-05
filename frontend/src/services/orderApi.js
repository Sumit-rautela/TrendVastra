import { api } from './api';

export const orderApi = {
  create: (order) => api('/api/orders', { method: 'POST', body: JSON.stringify(order) }),
  list: ({ signal } = {}) => api('/api/orders', { signal }),
};
