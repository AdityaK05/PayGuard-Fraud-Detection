/**
 * PayGuard – Axios API Client
 * ============================
 * Configured HTTP client with JWT interceptors, base URL,
 * error extraction, and automatic single-flight token refresh.
 */

import axios from "axios"

const API_BASE_URL =
  import.meta.env.VITE_API_URL ||
  (typeof window !== "undefined" &&
  (window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1")
    ? "http://127.0.0.1:8000"
    : "https://payguard-api-eig3.onrender.com")

export const AUTH_STORAGE_KEYS = [
  "payguard_access_token",
  "payguard_refresh_token",
  "payguard_user",
] as const

export function clearAuthStorage(): void {
  for (const key of AUTH_STORAGE_KEYS) {
    localStorage.removeItem(key)
  }
}

/**
 * Safely extract a human-readable error message from Axios/FastAPI errors.
 * Handles string detail, Pydantic 422 arrays of `{ msg }`, object detail,
 * timeouts (`ECONNABORTED`), and missing-response network failures.
 */
export function extractApiError(err: any, fallback = "An unexpected error occurred."): string {
  if (!err) return fallback

  const detail = err?.response?.data?.detail
  if (typeof detail === "string" && detail.trim()) {
    return detail.trim()
  }

  if (Array.isArray(detail) && detail.length > 0) {
    const messages = detail
      .map((item: any) => {
        if (typeof item === "string") return item
        if (item && typeof item === "object") {
          const msg = item.msg || item.message
          const loc = Array.isArray(item.loc)
            ? item.loc.filter((part: any) => part !== "body").join(".")
            : ""
          if (msg && loc) return `${loc}: ${msg}`
          if (msg) return String(msg)
          return JSON.stringify(item)
        }
        return String(item)
      })
      .filter(Boolean)
    if (messages.length > 0) return messages.join("; ")
  }

  if (detail && typeof detail === "object") {
    if (typeof detail.message === "string" && detail.message.trim()) {
      return detail.message.trim()
    }
    if (typeof detail.msg === "string" && detail.msg.trim()) {
      return detail.msg.trim()
    }
    try {
      return JSON.stringify(detail)
    } catch {
      return fallback
    }
  }

  if (
    err?.code === "ECONNABORTED" ||
    (typeof err?.message === "string" && err.message.toLowerCase().includes("timeout"))
  ) {
    return "Request timed out. Please try again."
  }

  if (axios.isAxiosError(err) && !err.response) {
    return "Unable to reach PayGuard API server. Please check your connection and try again."
  }

  if (typeof err?.message === "string" && err.message.trim()) {
    return err.message.trim()
  }

  return fallback
}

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
const AUTH_SKIP_REFRESH_RE = /\/auth\/(login|register|refresh)/
let refreshPromise: Promise<string> | null = null

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config
    const requestUrl = String(originalRequest?.url || "")
    const shouldSkipAuthRetry = AUTH_SKIP_REFRESH_RE.test(requestUrl)

    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !shouldSkipAuthRetry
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
          clearAuthStorage()
          window.location.href = "/login"
          return Promise.reject(refreshError)
        }
      } else {
        clearAuthStorage()
        window.location.href = "/login"
      }
    }

    return Promise.reject(error)
  }
)

export default api
