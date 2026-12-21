import { useState, useEffect, useCallback } from "react"
import { ShieldCheck, Check, X, RefreshCw, AlertCircle, Loader2 } from "lucide-react"
import { GlassCard } from "@/components/ui/GlassCard"
import { RiskBadge } from "@/components/ui/RiskBadge"
import { ShapBreakdown } from "@/components/ui/ShapBreakdown"
import { Skeleton } from "@/components/ui/Skeleton"
import api, { extractApiError } from "@/lib/api"
import { RISK_THRESHOLDS, getRiskLevelLabel } from "@/lib/utils"

interface Transaction {
  id: number
  transaction_id: string
  amount: number
  merchant_category?: string | null
  merchant_id?: string | null
  risk_score: number | null
  risk_level?: string | null
  timestamp: string
  bank_name?: string | null
  location_city?: string | null
  status?: string | null
  shap_explanation?: unknown
  shap_summary?: string | null
}

export default function ReviewQueuePage() {
  const [queue, setQueue] = useState<Transaction[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [actionError, setActionError] = useState("")
  const [actionInProgress, setActionInProgress] = useState<string | null>(null)
  const [refreshTick, setRefreshTick] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError("")

    api
      .get<{ transactions: Transaction[] }>("/transactions?page=1&per_page=100", {
        signal: controller.signal,
      })
      .then(({ data }) => {
        if (controller.signal.aborted) return
        const all = Array.isArray(data?.transactions) ? data.transactions : []
        const flagged = all.filter(
          (t) =>
            t.status === "review" ||
            t.status === "blocked" ||
            t.risk_level === "fraud" ||
            t.risk_level === "medium" ||
            (t.risk_score ?? 0) >= RISK_THRESHOLDS.REVIEW
        )
        setQueue(flagged)
      })
      .catch((err) => {
        if (controller.signal.aborted || err?.name === "CanceledError" || err?.code === "ERR_CANCELED") {
          return
        }
        setError(extractApiError(err, "Unable to load review queue."))
        setQueue([])
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })

    return () => {
      controller.abort()
    }
  }, [refreshTick])

  const handleDecision = useCallback(
    async (transactionId: string, decision: "approve" | "block") => {
      setActionInProgress(transactionId)
      setActionError("")
      try {
        await api.patch(`/transactions/${encodeURIComponent(transactionId)}/review`, {
          decision,
        })
        setQueue((prev) => prev.filter((item) => item.transaction_id !== transactionId))
      } catch (err) {
        setActionError(
          extractApiError(
            err,
            `Failed to ${decision} transaction ${transactionId}. Please try again.`
          )
        )
      } finally {
        setActionInProgress(null)
      }
    },
    []
  )

  return (
    <div className="flex flex-col gap-8 max-w-[1500px] mx-auto animate-fadeIn">
      {/* ── Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="w-1.5 h-1.5 rounded-full bg-pg-amber" />
            <span className="text-[11px] font-semibold text-pg-amber tracking-wider uppercase">
              Human-in-the-Loop
            </span>
            <span className="text-pg-text-muted">·</span>
            <span className="text-[11px] text-pg-text-muted font-medium">Triage Queue</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-pg-text-white">
            Incident Review Queue
          </h1>
          <p className="text-[13px] text-pg-text-muted mt-1">
            Suspicious anomaly transactions requiring operational review or automated policy override.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <span className="text-[12px] font-medium text-pg-text-bright px-3.5 py-1.5 rounded-xl bg-pg-surface-2 border border-pg-border">
            Pending Review:{" "}
            <strong className="text-pg-accent font-semibold ml-1">{queue.length}</strong>
          </span>
          <button
            type="button"
            onClick={() => setRefreshTick((t) => t + 1)}
            aria-label="Refresh review queue"
            className="ios-glass-button px-3 py-1.5 text-[12px] flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} strokeWidth={1.75} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {(error || actionError) && (
        <div
          role="alert"
          className="p-3.5 rounded-xl bg-pg-red-soft text-pg-red text-[12px] border border-pg-red/25 flex items-center gap-2"
        >
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{actionError || error}</span>
        </div>
      )}

      {/* ── Grid ── */}
      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          <Skeleton className="h-[320px] rounded-xl" />
          <Skeleton className="h-[320px] rounded-xl" />
          <Skeleton className="h-[320px] rounded-xl" />
        </div>
      ) : queue.length === 0 ? (
        <GlassCard className="py-20 flex flex-col items-center justify-center text-center">
          <div className="w-12 h-12 rounded-xl bg-pg-green-soft border border-pg-green/25 text-pg-green flex items-center justify-center mb-3">
            <ShieldCheck className="w-6 h-6" strokeWidth={1.75} />
          </div>
          <h3 className="text-[15px] font-semibold text-pg-text-white">Queue Cleared & Clean</h3>
          <p className="text-[12px] text-pg-text-muted max-w-sm mt-1">
            No transactions currently violate risk thresholds or require manual verification.
          </p>
        </GlassCard>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {queue.map((tx) => {
            const normalizedLevel = getRiskLevelLabel(
              tx.status ?? undefined,
              tx.risk_level ?? undefined,
              tx.risk_score ?? undefined
            )
            const isFraud = normalizedLevel === "blocked" || tx.risk_level === "fraud"
            const isBusy = actionInProgress === tx.transaction_id

            return (
              <GlassCard
                key={tx.transaction_id || tx.id}
                variant={isFraud ? "danger" : "default"}
                className="flex flex-col justify-between transition-all duration-200"
              >
                <div className="flex flex-col gap-4">
                  <div className="flex items-center justify-between pb-3 border-b border-pg-border">
                    <span className="font-mono text-[12px] font-medium text-pg-accent truncate max-w-[160px]" title={tx.transaction_id}>
                      {tx.transaction_id}
                    </span>
                    <RiskBadge
                      level={isFraud ? "blocked" : "review"}
                      score={tx.risk_score}
                      size="sm"
                    />
                  </div>

                  <div>
                    <div className="text-2xl font-semibold text-pg-text-white tracking-tight">
                      ₹{Number(tx.amount || 0).toLocaleString()}
                    </div>
                    <div className="text-[12px] text-pg-text-muted capitalize mt-0.5">
                      {tx.merchant_category || "General"} · {tx.location_city || "Unknown Location"}
                    </div>
                  </div>

                  <div className="space-y-2 text-[12px] py-3 border-y border-pg-border">
                    <div className="flex justify-between gap-2">
                      <span className="text-pg-text-muted">Merchant Ref:</span>
                      <span className="font-medium text-pg-text-bright font-mono truncate max-w-[170px]">
                        {tx.merchant_id || "N/A"}
                      </span>
                    </div>
                    <div className="flex justify-between gap-2">
                      <span className="text-pg-text-muted">Bank Network:</span>
                      <span className="font-medium text-pg-text-bright">
                        {tx.bank_name || "Unknown"}
                      </span>
                    </div>
                    <div className="flex justify-between gap-2">
                      <span className="text-pg-text-muted">Timestamp:</span>
                      <span className="text-pg-text-muted font-mono text-[11px]">
                        {tx.timestamp ? new Date(tx.timestamp).toLocaleString() : "—"}
                      </span>
                    </div>
                  </div>

                  <ShapBreakdown
                    shap={tx.shap_explanation}
                    summary={tx.shap_summary}
                    compact
                    maxItems={4}
                    title="Risk Drivers"
                  />
                </div>

                <div className="pt-4 border-t border-pg-border flex gap-3 mt-5">
                  <button
                    type="button"
                    onClick={() => handleDecision(tx.transaction_id, "approve")}
                    disabled={isBusy}
                    aria-label={`Approve transaction ${tx.transaction_id}`}
                    className="flex-1 py-2 rounded-lg border border-pg-green/25 bg-pg-green-soft text-pg-green font-medium text-[12px] hover:opacity-90 transition-all duration-150 flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50"
                  >
                    {isBusy ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <Check className="w-3.5 h-3.5" strokeWidth={1.75} />
                    )}
                    <span>Approve</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDecision(tx.transaction_id, "block")}
                    disabled={isBusy}
                    aria-label={`Block fraud transaction ${tx.transaction_id}`}
                    className="flex-1 py-2 rounded-lg border border-pg-red/25 bg-pg-red-soft text-pg-red font-medium text-[12px] hover:opacity-90 transition-all duration-150 flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50"
                  >
                    {isBusy ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <X className="w-3.5 h-3.5" strokeWidth={1.75} />
                    )}
                    <span>Block Fraud</span>
                  </button>
                </div>
              </GlassCard>
            )
          })}
        </div>
      )}
    </div>
  )
}
