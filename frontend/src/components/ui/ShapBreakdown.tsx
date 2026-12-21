import { useMemo } from "react"
import { cn, formatShapEntries } from "@/lib/utils"

interface ShapBreakdownProps {
  shap: unknown
  summary?: string | null
  maxItems?: number
  title?: string
  compact?: boolean
  className?: string
}

/**
 * Shared TreeSHAP explanation renderer with diverging safe (green) vs
 * threat (red) horizontal bars, signed monospace attributions, and
 * clean empty-state feedback.
 */
export function ShapBreakdown({
  shap,
  summary,
  maxItems = 8,
  title = "Primary Risk Factors",
  compact = false,
  className = "",
}: ShapBreakdownProps) {
  const entries = useMemo(() => formatShapEntries(shap).slice(0, maxItems), [shap, maxItems])
  const maxAbs = useMemo(
    () => entries.reduce((acc, item) => Math.max(acc, Math.abs(item.value)), 0) || 1,
    [entries]
  )

  return (
    <div className={cn("flex flex-col gap-2.5", className)}>
      <div className="flex items-center justify-between gap-2">
        <span className="text-[12px] font-semibold text-pg-text-bright">{title}</span>
        <span className="text-[10px] text-pg-text-muted uppercase tracking-wider">
          TreeSHAP Attribution
        </span>
      </div>

      {summary && summary.trim() && (
        <p className="text-[11px] leading-relaxed text-pg-text bg-pg-surface-2/80 border border-pg-border rounded-lg px-3 py-2">
          {summary.trim()}
        </p>
      )}

      {entries.length === 0 ? (
        <div className="text-[11px] text-pg-text-muted italic rounded-lg border border-dashed border-pg-border bg-pg-surface-2/40 px-3 py-2.5">
          No TreeSHAP feature explanation is available for this transaction.
        </div>
      ) : (
        <div
          className={cn(
            compact ? "grid grid-cols-1 gap-2" : "grid grid-cols-1 sm:grid-cols-2 gap-x-6 gap-y-2.5"
          )}
        >
          {entries.map((entry) => {
            const isThreat = entry.value > 0
            const isNeutral = entry.value === 0
            const pct = Math.min(100, (Math.abs(entry.value) / maxAbs) * 100)
            const formatted = `${isThreat ? "+" : ""}${entry.value.toFixed(3)}`

            return (
              <div key={entry.label} className="flex flex-col gap-1 text-[11px]">
                <div className="flex items-center justify-between gap-2">
                  <span
                    className="text-pg-text-muted font-medium truncate"
                    title={entry.label}
                  >
                    {entry.label}
                  </span>
                  <span
                    className={cn(
                      "font-semibold font-mono shrink-0",
                      isNeutral
                        ? "text-pg-text-muted"
                        : isThreat
                        ? "text-pg-red"
                        : "text-pg-green"
                    )}
                  >
                    {formatted} {isNeutral ? "" : isThreat ? "(Threat)" : "(Safe)"}
                  </span>
                </div>

                <div className="h-1.5 w-full rounded-full bg-pg-surface-3 overflow-hidden flex">
                  <div className="w-1/2 flex justify-end">
                    {entry.value < 0 && (
                      <div
                        className="h-full bg-pg-green rounded-full transition-all duration-300"
                        style={{ width: `${pct}%` }}
                      />
                    )}
                  </div>
                  <div className="w-1/2 flex justify-start">
                    {entry.value > 0 && (
                      <div
                        className="h-full bg-pg-red rounded-full transition-all duration-300"
                        style={{ width: `${pct}%` }}
                      />
                    )}
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
