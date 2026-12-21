/**
 * PayGuard – Axios API Client
 * ============================
 * Configured HTTP client with JWT interceptors, base URL,
 * and automatic token refresh.
 */

import axios from "axios"

const API_BASE_URL =
  import.meta.env.VITE_API_URL ||
  (typeof window !== "undefined" &&
  (window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1")
    ? "http://127.0.0.1:8000"
    : "https://payguard-api-eig3.onrender.com")

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    "Content-Type": "application/json",
  },
  timeout: 30000,
})

// ── Request Interceptor: Attach JWT ──────────────────────────
api.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem("payguard_access_token")
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error)
)

// ── Response Interceptor: Handle 401 with single-flight refresh ─
let refreshPromise: Promise<string> | null = null

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config
    const isRefreshRequest = originalRequest?.url?.includes("/auth/refresh")

    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !isRefreshRequest
    ) {
      originalRequest._retry = true

      const refreshToken = localStorage.getItem("payguard_refresh_token")
      if (refreshToken) {
        try {
          if (!refreshPromise) {
            refreshPromise = axios
              .post(`${API_BASE_URL}/auth/refresh`, {
                refresh_token: refreshToken,
              })
              .then(({ data }) => {
                localStorage.setItem("payguard_access_token", data.access_token)
                localStorage.setItem("payguard_refresh_token", data.refresh_token)
                return data.access_token as string
              })
              .finally(() => {
                refreshPromise = null
              })
          }

          const newAccessToken = await refreshPromise
          originalRequest.headers.Authorization = `Bearer ${newAccessToken}`
          return api(originalRequest)
        } catch (refreshError) {
          localStorage.removeItem("payguard_access_token")
          localStorage.removeItem("payguard_refresh_token")
          localStorage.removeItem("payguard_user")
          window.location.href = "/login"
          return Promise.reject(refreshError)
        }
      } else {
        localStorage.removeItem("payguard_access_token")
        localStorage.removeItem("payguard_user")
        window.location.href = "/login"
      }
    }

    return Promise.reject(error)
  }
)

export default api
