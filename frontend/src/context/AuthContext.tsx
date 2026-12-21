/**
 * PayGuard – Authentication Context
 * ====================================
 * Provides auth state (user, tokens) and methods (login, register, logout)
 * to the entire React component tree.
 */

import {
  createContext,
  useContext,
  useState,
  useCallback,
  useEffect,
  type ReactNode,
} from "react"
import api, { clearAuthStorage } from "@/lib/api"

interface User {
  id: number
  email: string
  name: string
  role: string
  is_active: boolean
  created_at: string
}

interface AuthContextType {
  user: User | null
  isAuthenticated: boolean
  isLoading: boolean
  login: (email: string, password: string) => Promise<void>
  register: (email: string, name: string, password: string) => Promise<void>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthContextType | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  // Hydrate & verify session against backend on mount
  useEffect(() => {
    let active = true
    const token = localStorage.getItem("payguard_access_token")
    const stored = localStorage.getItem("payguard_user")

    if (!token) {
      if (stored) clearAuthStorage()
      setIsLoading(false)
      return
    }

    if (stored) {
      try {
        setUser(JSON.parse(stored))
      } catch {
        clearAuthStorage()
        setUser(null)
        setIsLoading(false)
        return
      }
    }

    api
      .get<User>("/user/profile")
      .then(({ data }) => {
        if (!active) return
        localStorage.setItem("payguard_user", JSON.stringify(data))
        setUser(data)
      })
      .catch(() => {
        if (!active) return
        clearAuthStorage()
        setUser(null)
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
    }
  }, [])

  const login = useCallback(async (email: string, password: string) => {
    const { data } = await api.post("/auth/login", { email, password })
    const { user: userData, tokens } = data

    localStorage.setItem("payguard_access_token", tokens.access_token)
    localStorage.setItem("payguard_refresh_token", tokens.refresh_token)
    localStorage.setItem("payguard_user", JSON.stringify(userData))
    setUser(userData)
  }, [])

  const register = useCallback(async (email: string, name: string, password: string) => {
    const { data } = await api.post("/auth/register", {
      email,
      name,
      password,
    })
    const { user: userData, tokens } = data

    localStorage.setItem("payguard_access_token", tokens.access_token)
    localStorage.setItem("payguard_refresh_token", tokens.refresh_token)
    localStorage.setItem("payguard_user", JSON.stringify(userData))
    setUser(userData)
  }, [])

  const logout = useCallback(async () => {
    const refreshToken = localStorage.getItem("payguard_refresh_token")
    try {
      await api.post("/auth/logout", { refresh_token: refreshToken })
    } catch {
      // Best-effort revocation; ignore network or missing-endpoint errors
    } finally {
      clearAuthStorage()
      setUser(null)
    }
  }, [])

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: !!user,
        isLoading,
        login,
        register,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextType {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider")
  }
  return context
}
