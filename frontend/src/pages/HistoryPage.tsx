import { useState, useEffect, useCallback, type KeyboardEvent } from "react"
import { Search, RefreshCw, ChevronDown, ChevronUp, AlertCircle } from "lucide-react"
import { GlassCard } from "@/components/ui/GlassCard"
import { RiskBadge } from "@/components/ui/RiskBadge"
import { ShapBreakdown } from "@/components/ui/ShapBreakdown"
import { Skeleton } from "@/components/ui/Skeleton"
import api, { extractApiError } from "@/lib/api"
import { getRiskColorClass, getRiskLevelLabel } from "@/lib/utils"

interface Transaction {
  id: number
  transaction_id?: string | null
  payment_type?: string | null
  amount: number
  merchant_category?: string | null
  merchant_id?: string | null
  bank_name?: string | null
  location_city?: string | null
  status?: string | null
  timestamp: string
  risk_score: number | null
  risk_level: string | null
  shap_explanation?: unknown
  shap_summary?: string | null
}

const PER_PAGE = 15

export default function HistoryPage() {
  const [transactions, setTransactions] = useState<Transaction[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState("")
  const [debouncedSearch, setDebouncedSearch] = useState("")
  const [filterStatus, setFilterStatus] = useState<"all" | "approved" | "blocked" | "review">("all")
  const [refreshTick, setRefreshTick] = useState(0)

  // Debounce search query and reset page to 1
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim())
      setPage(1)
    }, 300)
    return () => window.clearTimeout(timer)
  }, [search])

  const handleStatusChange = useCallback((st: "all" | "approved" | "blocked" | "review") => {
    setFilterStatus(st)
    setPage(1)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError("")

    const params = new URLSearchParams({
      page: String(page),
      per_page: String(PER_PAGE),
    })
    if (debouncedSearch) params.set("search", debouncedSearch)
    if (filterStatus !== "all") params.set("status", filterStatus)

    api
      .get<{ transactions: Transaction[]; total: number }>(
        `/transactions?${params.toString()}`,
        { signal: controller.signal }
      )
      .then(({ data }) => {
        if (controller.signal.aborted) return
        setTransactions(Array.isArray(data?.transactions) ? data.transactions : [])
        setTotal(typeof data?.total === "number" ? data.total : 0)
      })
      .catch((err) => {
        if (controller.signal.aborted || err?.name === "CanceledError" || err?.code === "ERR_CANCELED") {
          return
        }
        setError(extractApiError(err, "Failed to load transaction ledger."))
        setTransactions([])
        setTotal(0)
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })

    return () => {
      controller.abort()
    }
  }, [page, debouncedSearch, filterStatus, refreshTick])

  const totalPages = Math.max(1, Math.ceil(total / PER_PAGE))

  return (
    <div className="flex flex-col gap-8 max-w-[1500px] mx-auto animate-fadeIn">
      {/* ── Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="w-1.5 h-1.5 rounded-full bg-pg-accent" />
            <span className="text-[11px] font-semibold text-pg-accent tracking-wider uppercase">
              Compliance & Forensics
            </span>
            <span className="text-pg-text-muted">·</span>
            <span className="text-[11px] text-pg-text-muted font-medium">Audit Ledger</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-pg-text-white">
            Audit Ledger
          </h1>
          <p className="text-[13px] text-pg-text-muted mt-1">
            Complete historical transaction audit ledger with real-time risk scores and TreeSHAP attributions.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setRefreshTick((t) => t + 1)}
            aria-label="Refresh transaction ledger"
            className="ios-glass-button px-3.5 py-1.5 text-[12px] flex items-center gap-1.5"
            title="Refresh Ledger"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} strokeWidth={1.75} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* ── Table Card ── */}
      <GlassCard className="p-0 overflow-hidden flex flex-col">
        {/* Filter Bar */}
        <div className="p-4 sm:p-5 border-b border-pg-border flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
          <div className="relative flex-1 max-w-md">
            <Search
              className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-pg-text-muted"
              strokeWidth={1.75}
            />
            <input
              type="text"
              aria-label="Search transactions"
              placeholder="Search by Transaction ID, Merchant, City, or Bank..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full ios-glass-input pl-10 pr-4 py-2 text-[13px] text-pg-text-bright placeholder:text-pg-text-muted"
            />
          </div>

          <div
            role="group"
            aria-label="Filter by transaction status"
            className="flex items-center gap-1 p-1 rounded-xl bg-pg-surface-2 border border-pg-border text-[12px]"
          >
            {(["all", "approved", "review", "blocked"] as const).map((st) => (
              <button
                key={st}
                type="button"
                aria-pressed={filterStatus === st}
                onClick={() => handleStatusChange(st)}
                className={`px-3 py-1 rounded-lg font-medium capitalize transition-all duration-150 cursor-pointer text-[11px] ${
                  filterStatus === st
                    ? "bg-pg-accent-soft text-pg-text-bright border border-pg-border-active shadow-sm"
                    : "text-pg-text-muted hover:text-pg-text-bright"
                }`}
              >
                {st}
              </button>
            ))}
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="m-4 p-3 rounded-xl bg-pg-red-soft text-pg-red text-[12px] border border-pg-red/25 flex items-center gap-2"
          >
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Content */}
        {loading ? (
          <div className="p-6 space-y-3">
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
            <Skeleton className="h-12" />
          </div>
        ) : transactions.length === 0 ? (
          <div className="py-16 text-center text-pg-text-muted flex flex-col items-center">
            <p className="text-[14px] font-semibold text-pg-text-bright">
              No ledger records match the query
            </p>
            <p className="text-[12px] mt-1">
              Try resetting the search terms or status filters.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-pg-border bg-pg-surface-2/60 text-[11px] font-semibold text-pg-text-muted uppercase tracking-wider">
                  <th className="py-3.5 px-5">Transaction Token</th>
                  <th className="py-3.5 px-4">Merchant / City</th>
                  <th className="py-3.5 px-4">Channel</th>
                  <th className="py-3.5 px-4 text-right">Amount</th>
                  <th className="py-3.5 px-4 text-center">Risk Score</th>
                  <th className="py-3.5 px-4 text-center">Decision</th>
                  <th className="py-3.5 px-5 text-right">Timestamp</th>
                  <th className="py-3.5 px-3 text-right">
                    <span className="sr-only">Expand</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {transactions.map((tx) => (
                  <LedgerRow key={tx.transaction_id || tx.id} tx={tx} />
                ))}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        {total > PER_PAGE && (
          <div className="p-4 border-t border-pg-border flex items-center justify-between text-[12px] text-pg-text-muted">
            <div>
              Page {page} of {totalPages} · {total.toLocaleString()} total transactions
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page <= 1}
                className="ios-glass-button px-3 py-1.5 text-[12px] disabled:opacity-30"
              >
                Previous
              </button>
              <button
                type="button"
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page >= totalPages}
                className="ios-glass-button px-3 py-1.5 text-[12px] disabled:opacity-30"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </GlassCard>
    </div>
  )
}

function LedgerRow({ tx }: { tx: Transaction }) {
  const [expanded, setExpanded] = useState(false)

  const merchantIdLabel = (tx.merchant_id || "N/A").slice(0, 8)
  const categoryLabel = tx.merchant_category || "General"
  const txToken = tx.transaction_id || "Unknown"
  const badgeLevel = getRiskLevelLabel(
    tx.status ?? undefined,
    tx.risk_level ?? undefined,
    tx.risk_score ?? undefined
  )

  const toggleExpanded = () => setExpanded((prev) => !prev)
  const handleKeyDown = (e: KeyboardEvent<HTMLTableRowElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault()
      toggleExpanded()
    }
  }

  return (
    <>
      <tr
        role="button"
        tabIndex={0}
        aria-expanded={expanded}
        onClick={toggleExpanded}
        onKeyDown={handleKeyDown}
        className="border-b border-pg-border/40 text-[13px] hover:bg-pg-surface-2/60 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-pg-accent/40 transition-colors cursor-pointer group"
      >
        <td className="py-3.5 px-5 font-mono text-[12px] font-semibold text-pg-accent">
          {txToken}
        </td>
        <td className="py-3.5 px-4">
          <div className="font-semibold text-pg-text-bright capitalize">
            {categoryLabel}{" "}
            <span className="text-[11px] font-normal text-pg-text-muted">({merchantIdLabel})</span>
          </div>
          <div className="text-[11px] text-pg-text-muted">{tx.location_city || "Unknown City"}</div>
        </td>
        <td className="py-3.5 px-4 text-pg-text-muted uppercase text-[11px] font-semibold">
          {tx.payment_type || "—"}
        </td>
        <td className="py-3.5 px-4 text-right font-sans font-bold text-pg-text-bright">
          ₹{Number(tx.amount || 0).toLocaleString()}
        </td>
        <td className="py-3.5 px-4 text-center">
          {tx.risk_score !== null && tx.risk_score !== undefined ? (
            <span className={`font-mono font-bold text-[13px] ${getRiskColorClass(tx.risk_score)}`}>
              {tx.risk_score}%
            </span>
          ) : (
            <span className="text-pg-text-muted">—</span>
          )}
        </td>
        <td className="py-3.5 px-4 text-center">
          <RiskBadge level={badgeLevel} size="sm" />
        </td>
        <td className="py-3.5 px-5 text-right text-pg-text-muted text-[11px]">
          {tx.timestamp
            ? new Date(tx.timestamp).toLocaleString(undefined, {
                month: "short",
                day: "numeric",
                hour: "2-digit",
                minute: "2-digit",
              })
            : "—"}
        </td>
        <td className="py-3.5 px-3 text-right">
          <button
            type="button"
            aria-label={expanded ? `Collapse details for ${txToken}` : `Expand details for ${txToken}`}
            aria-expanded={expanded}
            onClick={(e) => {
              e.stopPropagation()
              toggleExpanded()
            }}
            className="p-1 rounded text-pg-text-muted hover:text-pg-text-bright cursor-pointer"
          >
            {expanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>
        </td>
      </tr>

      {/* Expanded SHAP Explainability Drawer */}
      {expanded && (
        <tr className="bg-pg-surface-2/40 border-b border-pg-border/60">
          <td colSpan={8} className="p-5">
            <div className="rounded-2xl border border-pg-border p-5 bg-pg-surface/90 shadow-sm flex flex-col gap-4">
              <div className="flex items-center justify-between pb-3 border-b border-pg-border/60">
                <div>
                  <h4 className="text-[13px] font-bold text-pg-text-bright">
                    Forensic Risk Factor Breakdown
                  </h4>
                  <p className="text-[11px] text-pg-text-muted">
                    Signal contributions driving the assessed risk level.
                  </p>
                </div>
                <RiskBadge level={badgeLevel} score={tx.risk_score} />
              </div>

              <ShapBreakdown
                shap={tx.shap_explanation}
                summary={tx.shap_summary}
                title="TreeSHAP Feature Impacts"
              />
            </div>
          </td>
        </tr>
      )}
    </>
  )
}
