import React, { useState } from "react"
import { useNavigate, Link, Navigate } from "react-router-dom"
import { ArrowRight, Lock, Mail, Loader2 } from "lucide-react"
import { useAuth } from "@/context/AuthContext"
import { extractApiError } from "@/lib/api"
import { GlassCard } from "@/components/ui/GlassCard"
import { PayGuardLogo } from "@/components/ui/PayGuardLogo"

export default function LoginPage() {
  const navigate = useNavigate()
  const { login, isAuthenticated, isLoading } = useAuth()

  const [formData, setFormData] = useState({ email: "", password: "" })
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)

  if (!isLoading && isAuthenticated) {
    return <Navigate to="/dashboard" replace />
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    setError("")

    try {
      await login(formData.email.trim(), formData.password)
      navigate("/dashboard", { replace: true })
    } catch (err: any) {
      setError(extractApiError(err, "Invalid credentials or authorization service unavailable."))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="relative min-h-[calc(100vh-60px)] flex flex-col items-center justify-center p-4 sm:p-6 animate-fadeIn">
      <GlassCard className="w-full max-w-[420px] p-8 sm:p-10 border-pg-border">
        <div className="flex flex-col items-center text-center mb-8">
          <div className="mb-4">
            <PayGuardLogo size="lg" showText={false} />
          </div>
          <h2 className="text-2xl font-bold tracking-tight text-pg-text-white">
            PayGuard Enterprise
          </h2>
          <p className="text-[13px] text-pg-text-muted mt-1">
            Sign in to access real-time neural fraud intelligence.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label
              htmlFor="login-email"
              className="block text-[12px] font-medium text-pg-text-bright mb-1.5"
            >
              Work Email
            </label>
            <div className="relative">
              <Mail
                className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-pg-text-muted"
                strokeWidth={1.75}
              />
              <input
                id="login-email"
                name="email"
                type="email"
                autoComplete="email"
                required
                value={formData.email}
                onChange={(e) => setFormData({ ...formData, email: e.target.value })}
                className="w-full ios-glass-input pl-10 pr-4 py-2.5 text-[13px] text-pg-text-bright placeholder:text-pg-text-muted"
                placeholder="operator@bank.com"
              />
            </div>
          </div>

          <div>
            <label
              htmlFor="login-password"
              className="block text-[12px] font-medium text-pg-text-bright mb-1.5"
            >
              Password
            </label>
            <div className="relative">
              <Lock
                className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-pg-text-muted"
                strokeWidth={1.75}
              />
              <input
                id="login-password"
                name="password"
                type="password"
                autoComplete="current-password"
                required
                value={formData.password}
                onChange={(e) => setFormData({ ...formData, password: e.target.value })}
                className="w-full ios-glass-input pl-10 pr-4 py-2.5 text-[13px] text-pg-text-bright placeholder:text-pg-text-muted"
                placeholder="Enter your password"
              />
            </div>
          </div>

          {error && (
            <div
              role="alert"
              className="p-3 rounded-lg bg-pg-red-soft text-pg-red text-[12px] border border-pg-red/25 font-medium"
            >
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="ios-glass-button-primary w-full py-2.5 text-[13px] flex items-center justify-center gap-2 mt-6 cursor-pointer disabled:opacity-60"
          >
            {loading ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Verifying Credentials...</span>
              </>
            ) : (
              <>
                <span>Sign In to Console</span>
                <ArrowRight className="w-4 h-4" strokeWidth={1.75} />
              </>
            )}
          </button>
        </form>

        <div className="text-center mt-6 pt-5 border-t border-pg-border text-[12px] text-pg-text-muted">
          Need operator clearance?{" "}
          <Link to="/signup" className="text-pg-accent font-medium hover:underline">
            Request Access
          </Link>
        </div>
      </GlassCard>
    </div>
  )
}
