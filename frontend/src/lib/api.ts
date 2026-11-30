import axios from "axios";
import { getAccessToken, clearAccessToken } from "./tokenStore";
import { reportRequestFailure } from "./clientErrors";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 40_000,
  headers: {
    "Content-Type": "application/json",
  },
});

// Attach JWT token to every request. The token lives in the in-memory token
// store (FE-101) — never in localStorage, which any XSS could read outright.
api.interceptors.request.use((config) => {
  if (typeof window !== "undefined") {
    const token = getAccessToken();
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }
  return config;
});

// Handle 401 responses globally
api.interceptors.response.use(
  (response) => response,
  (error) => {
    reportRequestFailure(error);
    if (error.response?.status === 401 && typeof window !== "undefined") {
      // Don't redirect when we're already on /login or registering/logging in —
      // the login page fires unauthenticated API calls (trust-stats) and a
      // redirect here used to loop the page into itself forever.
      const path = window.location.pathname;
      const isAuthFlow =
        path === "/login" ||
        path.startsWith("/reset-password") ||
        path.startsWith("/verify-email") ||
        path.startsWith("/forgot-password");
      const isAuthRequest = (error.config?.url ?? "").includes("/auth/");
      if (!isAuthFlow) {
        clearAccessToken();
        if (path !== "/login") {
          window.location.href = "/login";
        }
      } else if (isAuthRequest && path === "/login") {
        clearAccessToken();
      }
    }
    return Promise.reject(error);
  }
);

export default api;
