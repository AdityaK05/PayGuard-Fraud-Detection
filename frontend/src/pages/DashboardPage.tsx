import { useState, useEffect } from "react"
import { Link } from "react-router-dom"
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts"
import {
  ShieldAlert,
  Zap,
  Activity,
  ArrowUpRight,
  Clock,
  ScanLine,
  AlertCircle,
} from "lucide-react"
import { GlassCard } from "@/components/ui/GlassCard"
import { KpiCard } from "@/components/ui/KpiCard"
import { RiskBadge } from "@/components/ui/RiskBadge"
import { Skeleton } from "@/components/ui/Skeleton"
import api, { extractApiError } from "@/lib/api"
import { RISK_THRESHOLDS, getRiskColorClass, getRiskLevelLabel } from "@/lib/utils"

interface DailyPoint {
  day: string
  safe: number
  risk: number
}

interface Stats {
  total_transactions: number
  total_fraud: number
  total_approved: number
  total_blocked?: number
  fraud_rate?: number
  avg_risk_score: number
  daily_transactions?: DailyPoint[]
}

interface Tx {
  id: number
  transaction_id?: string | null
  amount: number
  status?: string
  payment_type?: string
  merchant_category?: string
  bank_name?: string
  timestamp?: string
  risk_score?: number | null
  risk_level?: string | null
}

function getSystemHealth(total: number, avgRisk: number): {
  label: string
  badgeClass: string
} {
  if (total === 0) {
    return {
      label: "No Data",
      badgeClass: "text-pg-text-muted bg-pg-surface-2 border-pg-border",
    }
  }
  if (avgRisk >= RISK_THRESHOLDS.FRAUD) {
    return {
      label: "Critical",
      badgeClass: "text-pg-red bg-pg-red-soft border-pg-red/25",
    }
  }
  if (avgRisk >= RISK_THRESHOLDS.REVIEW) {
    return {
      label: "Elevated",
      badgeClass: "text-pg-amber bg-pg-amber-soft border-pg-amber/25",
    }
  }
  return {
    label: "Healthy",
    badgeClass: "text-pg-green bg-pg-green-soft border-pg-green/25",
  }
}

export default function DashboardPage() {
  const [stats, setStats] = useState<Stats | null>(null)
  const [txs, setTxs] = useState<Tx[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [timeRange, setTimeRange] = useState<"24h" | "7d" | "30d">("7d")

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError("")

    Promise.all([
      api.get<Stats>(`/dashboard?range=${timeRange}`, { signal: controller.signal }),
      api.get<{ transactions: Tx[] }>("/transactions?per_page=6", { signal: controller.signal }),
    ])
      .then(([statsRes, txsRes]) => {
        if (controller.signal.aborted) return
        setStats(statsRes.data ?? null)
        setTxs(Array.isArray(txsRes.data?.transactions) ? txsRes.data.transactions : [])
      })
      .catch((err) => {
        if (controller.signal.aborted || err?.name === "CanceledError" || err?.code === "ERR_CANCELED") {
          return
        }
        setError(extractApiError(err, "Unable to load dashboard telemetry."))
        setStats(null)
        setTxs([])
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      })

    return () => {
      controller.abort()
    }
  }, [timeRange])

  const totalVolume = stats?.total_transactions ?? 0
  const totalBlocked = stats?.total_blocked ?? stats?.total_fraud ?? 0
  const totalApproved = stats?.total_approved ?? 0
  const avgRisk = stats ? Math.round(stats.avg_risk_score ?? 0) : 0
  const fraudRatePct =
    stats && totalVolume > 0
      ? `${(((stats.fraud_rate ?? totalBlocked / totalVolume) * 100)).toFixed(1)}% of total`
      : "No volume"
  const approvalRatePct =
    stats && totalVolume > 0
      ? `${((totalApproved / totalVolume) * 100).toFixed(1)}%`
      : "—"
  const chartData = stats?.daily_transactions ?? []
  const health = getSystemHealth(totalVolume, avgRisk)

  return (
    <div className="flex flex-col gap-8 max-w-[1500px] mx-auto animate-fadeIn">
      {/* ── Executive Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="w-1.5 h-1.5 rounded-full bg-pg-accent" />
            <span className="text-[11px] font-semibold text-pg-accent tracking-wider uppercase">
              Real-Time Telemetry
            </span>
            <span className="text-pg-text-muted">·</span>
            <span className="text-[11px] text-pg-text-muted font-medium">Live Ingestion</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-pg-text-white">
            Executive Risk Pulse
          </h1>
          <p className="text-[13px] text-pg-text-muted mt-1">
            Real-time telemetry and automated anomaly prevention for UPI payment streams.
          </p>
        </div>

        <div className="flex items-center gap-3">
          {/* Segmented Time Switcher */}
          <div
            role="group"
            aria-label="Dashboard time range"
            className="inline-flex p-1 rounded-xl bg-pg-surface-2 border border-pg-border backdrop-blur-md"
          >
            {(["24h", "7d", "30d"] as const).map((r) => (
              <button
                key={r}
                type="button"
                aria-pressed={timeRange === r}
                onClick={() => setTimeRange(r)}
                className={`px-3 py-1 rounded-lg text-[11px] font-medium uppercase tracking-wider transition-all duration-150 cursor-pointer ${
                  timeRange === r
                    ? "bg-pg-accent-soft text-pg-text-bright border border-pg-border-active shadow-sm"
                    : "text-pg-text-muted hover:text-pg-text-bright"
                }`}
              >
                {r}
              </button>
            ))}
          </div>

          <Link
            to="/batch-scan"
            className="ios-glass-button-primary px-3.5 py-1.5 text-[12px] inline-flex items-center gap-2"
          >
            <ScanLine className="w-3.5 h-3.5" strokeWidth={1.75} />
            <span>Scan Transaction</span>
          </Link>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="p-3.5 rounded-xl bg-pg-red-soft text-pg-red text-[12px] border border-pg-red/25 flex items-center gap-2"
        >
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* ── KPI Metrics Grid ── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {loading ? (
          <>
            <Skeleton className="h-[125px] rounded-xl" />
            <Skeleton className="h-[125px] rounded-xl" />
            <Skeleton className="h-[125px] rounded-xl" />
            <Skeleton className="h-[125px] rounded-xl" />
          </>
        ) : (
          <>
            <KpiCard
              title="Volume Monitored"
              value={totalVolume.toLocaleString()}
              subtitle={`Window: ${timeRange.toUpperCase()}`}
              icon={<Activity className="w-4 h-4" strokeWidth={1.75} />}
            />
            <KpiCard
              title="Threats Intercepted"
              value={totalBlocked.toLocaleString()}
              trend={fraudRatePct}
              trendUp={false}
              danger={totalBlocked > 0}
              subtitle="Auto-blocked"
              icon={<ShieldAlert className="w-4 h-4 text-pg-red" strokeWidth={1.75} />}
            />
            <div className="relative rounded-xl border border-pg-border bg-pg-surface/80 backdrop-blur-md p-4 sm:p-5 flex flex-col justify-between transition-all duration-200 hover:border-pg-border-hover hover:-translate-y-0.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-medium tracking-wider text-pg-text-muted uppercase">
                  Mean Risk Index
                </span>
                <span className={`text-[10px] font-medium px-2 py-0.5 rounded-full border ${health.badgeClass}`}>
                  {health.label}
                </span>
              </div>
              <div className="my-1 flex items-baseline gap-2">
                <span className={`text-2xl sm:text-3xl font-semibold tracking-tight ${totalVolume > 0 ? getRiskColorClass(avgRisk) : "text-pg-text-muted"}`}>
                  {totalVolume > 0 ? `${avgRisk}%` : "—"}
                </span>
                <span className="text-[12px] text-pg-text-muted font-medium">composite risk</span>
              </div>
              <div className="w-full bg-pg-surface-3 h-1.5 rounded-full overflow-hidden mt-2">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${
                    avgRisk >= RISK_THRESHOLDS.FRAUD
                      ? "bg-pg-red"
                      : avgRisk >= RISK_THRESHOLDS.REVIEW
                      ? "bg-pg-amber"
                      : "bg-pg-green"
                  }`}
                  style={{ width: `${totalVolume > 0 ? Math.min(100, avgRisk) : 0}%` }}
                />
              </div>
            </div>
            <KpiCard
              title="Approval Rate"
              value={approvalRatePct}
              subtitle={`${totalApproved.toLocaleString()} approved`}
              icon={<Zap className="w-4 h-4 text-pg-accent" strokeWidth={1.75} />}
            />
          </>
        )}
      </div>

      {/* ── Main Analytical Section ── */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Telemetry Wave Chart */}
        <GlassCard className="lg:col-span-2 flex flex-col min-h-[440px]">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 border-b border-pg-border gap-2">
            <div>
              <h2 className="text-[15px] font-semibold text-pg-text-white tracking-tight">
                Continuous Telemetry Wave
              </h2>
              <p className="text-[12px] text-pg-text-muted">
                Transaction volume distribution ({timeRange.toUpperCase()}): Approved Safe vs Anomaly Intercepted
              </p>
            </div>
            <div className="flex items-center gap-4 text-[12px] font-medium text-pg-text-muted">
              <span className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-pg-green" /> Safe Traffic
              </span>
              <span className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-pg-red" /> Blocked Threats
              </span>
            </div>
          </div>

          <div className="flex-1 w-full pt-4 -ml-2 flex items-center justify-center">
            {loading ? (
              <Skeleton className="w-full h-[320px] rounded-xl ml-2" />
            ) : chartData.length === 0 ? (
              <div className="flex flex-col items-center justify-center text-center p-8 text-pg-text-muted">
                <Activity className="w-8 h-8 opacity-40 mb-2" strokeWidth={1.5} />
                <p className="text-[13px] font-medium text-pg-text-bright">
                  No telemetry data for this {timeRange.toUpperCase()} window
                </p>
                <p className="text-[11px] mt-1 max-w-xs">
                  Run a single or batch scan to generate real-time transaction metrics.
                </p>
              </div>
            ) : (
              <ResponsiveContainer width="100%" height={340}>
                <AreaChart data={chartData} margin={{ top: 10, right: 15, left: -10, bottom: 0 }}>
                  <defs>
                    <linearGradient id="safeGradient" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.25} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0.0} />
                    </linearGradient>
                    <linearGradient id="riskGradient" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#f43f5e" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="#f43f5e" stopOpacity={0.0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid
                    strokeDasharray="3 3"
                    vertical={false}
                    stroke="rgba(148, 163, 184, 0.14)"
                  />
                  <XAxis
                    dataKey="day"
                    axisLine={false}
                    tickLine={false}
                    tick={{ fill: "#94a3b8", fontSize: 11 }}
                    dy={8}
                  />
                  <YAxis
                    axisLine={false}
                    tickLine={false}
                    tick={{ fill: "#94a3b8", fontSize: 11 }}
                    allowDecimals={false}
                  />
                  <Tooltip
                    content={({ active, payload, label }) => {
                      if (!active || !payload || payload.length === 0) return null
                      const safeEntry = payload.find((item) => item.dataKey === "safe")
                      const riskEntry = payload.find((item) => item.dataKey === "risk")
                      return (
                        <div className="rounded-xl border border-pg-border bg-pg-surface/95 backdrop-blur-xl p-3 shadow-xl text-[12px]">
                          <div className="font-semibold text-pg-text-bright mb-1">{label}</div>
                          <div className="flex items-center justify-between gap-4 text-pg-green">
                            <span>Safe Volume:</span>
                            <span className="font-semibold font-mono">{safeEntry?.value ?? 0}</span>
                          </div>
                          <div className="flex items-center justify-between gap-4 text-pg-red">
                            <span>Threats Blocked:</span>
                            <span className="font-semibold font-mono">{riskEntry?.value ?? 0}</span>
                          </div>
                        </div>
                      )
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="safe"
                    stroke="#10b981"
                    strokeWidth={2}
                    fill="url(#safeGradient)"
                  />
                  <Area
                    type="monotone"
                    dataKey="risk"
                    stroke="#f43f5e"
                    strokeWidth={2}
                    fill="url(#riskGradient)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </GlassCard>

        {/* Live Decisions Feed */}
        <GlassCard className="flex flex-col min-h-[440px]">
          <div className="flex items-center justify-between pb-4 border-b border-pg-border">
            <div>
              <h2 className="text-[15px] font-semibold text-pg-text-white tracking-tight">
                Live Decisions Feed
              </h2>
              <p className="text-[12px] text-pg-text-muted">Instant streaming evaluation</p>
            </div>
            <Link
              to="/history"
              className="text-[12px] font-medium text-pg-accent hover:underline inline-flex items-center gap-1"
            >
              <span>View All</span>
              <ArrowUpRight className="w-3.5 h-3.5" strokeWidth={1.75} />
            </Link>
          </div>

          <div className="flex-1 overflow-y-auto mt-4 space-y-2 pr-1 max-h-[350px]">
            {loading ? (
              <div className="space-y-2.5 pt-2">
                <Skeleton className="h-12 rounded-lg" />
                <Skeleton className="h-12 rounded-lg" />
                <Skeleton className="h-12 rounded-lg" />
                <Skeleton className="h-12 rounded-lg" />
              </div>
            ) : txs.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center p-6 text-pg-text-muted">
                <Clock className="w-8 h-8 opacity-40 mb-2" strokeWidth={1.5} />
                <p className="text-[13px] font-medium text-pg-text-bright">
                  No transactions recorded yet
                </p>
                <p className="text-[11px] mt-1 text-pg-text-muted">
                  Run a single or batch scan to populate the intelligence stream.
                </p>
                <Link
                  to="/batch-scan"
                  className="mt-4 ios-glass-button-primary px-3.5 py-1.5 text-[12px]"
                >
                  Launch Scan
                </Link>
              </div>
            ) : (
              txs.map((tx) => {
                const txId = tx.transaction_id ? `${tx.transaction_id.slice(0, 14)}${tx.transaction_id.length > 14 ? "..." : ""}` : "Unknown ID"
                const badgeLevel = getRiskLevelLabel(
                  tx.status,
                  tx.risk_level ?? undefined,
                  tx.risk_score ?? undefined
                )
                return (
                  <div
                    key={tx.id}
                    className="p-3 rounded-lg border border-pg-border bg-pg-surface-2/60 hover:bg-pg-surface-2 hover:border-pg-border-hover transition-all duration-150 flex items-center justify-between group"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="w-7 h-7 rounded-lg bg-pg-accent-soft border border-pg-accent/20 flex items-center justify-center text-[10px] font-semibold text-pg-accent uppercase shrink-0">
                        {(tx.merchant_category || "UPI").slice(0, 2)}
                      </div>
                      <div className="min-w-0">
                        <div className="text-[13px] font-medium text-pg-text-bright flex items-center gap-2">
                          <span>₹{Number(tx.amount || 0).toLocaleString()}</span>
                          <span className="text-[11px] font-normal text-pg-text-muted capitalize truncate">
                            · {tx.merchant_category || "General"}
                          </span>
                        </div>
                        <div className="text-[10px] font-mono text-pg-text-muted truncate">
                          {txId}
                        </div>
                      </div>
                    </div>

                    <RiskBadge level={badgeLevel} score={tx.risk_score} size="sm" />
                  </div>
                )
              })
            )}
          </div>
        </GlassCard>
      </div>
    </div>
  )
}
