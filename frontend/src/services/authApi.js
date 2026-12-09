import { api } from './api';
const preserveCurrentSessionOnUnauthorized = { invalidateSessionOnUnauthorized: false };

export const authApi = {
  login: payload => api('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify(payload),
    ...preserveCurrentSessionOnUnauthorized,
  }),
  register: payload => api('/api/auth/register', {
    method: 'POST',
    body: JSON.stringify(payload),
    ...preserveCurrentSessionOnUnauthorized,
  }),
  getMe: () => api('/api/auth/get-me', preserveCurrentSessionOnUnauthorized),
  logout: () => api('/api/auth/logout', {
    method: 'GET',
    ...preserveCurrentSessionOnUnauthorized,
  }),
};
