/**
 * PayGuard – Utility Functions
 */

import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

/** Canonical risk score cutoffs aligned with backend FRAUD_BLOCK_THRESHOLD */
export const RISK_THRESHOLDS = {
  REVIEW: 25,
  FRAUD: 50,
} as const

/** Merge Tailwind classes safely */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/** Format currency in INR */
export function formatINR(amount: number): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(amount)
}

/** Format a date for display */
export function formatDate(date: string | Date): string {
  return new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(date))
}

/** Get risk badge class */
export function getRiskBadgeClass(level: string): string {
  switch (level) {
    case "safe":
    case "low":
    case "approved":
      return "badge-safe"
    case "medium":
    case "review":
    case "flagged":
      return "badge-medium"
    case "fraud":
    case "high":
    case "block":
    case "blocked":
      return "badge-fraud"
    default:
      return "badge-safe"
  }
}

/** Get risk color hex for charts */
export function getRiskColor(level: string): string {
  switch (level) {
    case "safe":
    case "low":
    case "approved":
      return "#10b981"
    case "medium":
    case "review":
    case "flagged":
      return "#f59e0b"
    case "fraud":
    case "high":
    case "block":
    case "blocked":
      return "#f43f5e"
    default:
      return "#94a3b8"
  }
}

/** Tailwind text color token for a 0–100 numeric risk score */
export function getRiskColorClass(score: number): string {
  if (score >= RISK_THRESHOLDS.FRAUD) return "text-pg-red"
  if (score >= RISK_THRESHOLDS.REVIEW) return "text-pg-amber"
  return "text-pg-green"
}

/** Normalize backend prediction, risk_level, or risk_score to canonical UI label */
export function getRiskLevelLabel(
  prediction?: string,
  riskLevel?: string,
  score?: number
): "blocked" | "review" | "approved" {
  const pred = prediction?.toLowerCase()
  const level = riskLevel?.toLowerCase()

  if (
    pred === "blocked" ||
    pred === "block" ||
    pred === "fraud" ||
    level === "fraud" ||
    level === "high" ||
    level === "blocked"
  ) {
    return "blocked"
  }

  if (
    pred === "review" ||
    pred === "flagged" ||
    pred === "suspicious" ||
    level === "medium" ||
    level === "review" ||
    level === "flagged"
  ) {
    return "review"
  }

  if (typeof score === "number" && Number.isFinite(score)) {
    if (score >= RISK_THRESHOLDS.FRAUD) return "blocked"
    if (score >= RISK_THRESHOLDS.REVIEW) return "review"
  }

  return "approved"
}

/** Convert snake_case feature names to concise human-readable labels */
function humanizeFeatureName(raw: string): string {
  const cleaned = raw.replace(/[._]+/g, " ").replace(/\s+/g, " ").trim()
  if (!cleaned) return "Unknown Factor"
  return cleaned
    .split(" ")
    .map((word) => {
      const upper = word.toUpperCase()
      if (["UPI", "IP", "ID", "OS", "P2P", "P2M", "INR", "ATM", "CVV", "KYC", "ML"].includes(upper)) {
        return upper
      }
      return word.charAt(0).toUpperCase() + word.slice(1).toLowerCase()
    })
    .join(" ")
}

function toFiniteNumber(value: unknown): number | null {
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null
  }
  if (typeof value === "string") {
    const trimmed = value.trim()
    if (!trimmed) return null
    const parsed = Number(trimmed)
    return Number.isFinite(parsed) ? parsed : null
  }
  if (value && typeof value === "object") {
    const record = value as Record<string, unknown>
    if ("shap_value" in record) return toFiniteNumber(record.shap_value)
    if ("impact" in record) return toFiniteNumber(record.impact)
    if ("value" in record) return toFiniteNumber(record.value)
  }
  return null
}

/**
 * Safely parse flat `Record<string, number>` or nested
 * `{ all_shap_values | top_features }` TreeSHAP payloads.
 * Returns finite entries sorted descending by |value|.
 */
export function formatShapEntries(shap: unknown): { label: string; value: number }[] {
  if (!shap || typeof shap !== "object") return []

  const root = shap as Record<string, unknown>
  const entriesByLabel = new Map<string, number>()

  const pushEntry = (key: string, rawVal: unknown) => {
    const num = toFiniteNumber(rawVal)
    if (num === null) return
    const label = humanizeFeatureName(key)
    const existing = entriesByLabel.get(label)
    if (existing === undefined || Math.abs(num) > Math.abs(existing)) {
      entriesByLabel.set(label, num)
    }
  }

  // Prefer all_shap_values, then top_features when nested payload is returned
  if (root.all_shap_values && typeof root.all_shap_values === "object" && !Array.isArray(root.all_shap_values)) {
    for (const [key, val] of Object.entries(root.all_shap_values as Record<string, unknown>)) {
      pushEntry(key, val)
    }
  } else if (Array.isArray(root.top_features)) {
    for (const item of root.top_features) {
      if (!item || typeof item !== "object") continue
      const rec = item as Record<string, unknown>
      const name = String(rec.feature ?? rec.name ?? rec.label ?? "").trim()
      if (!name) continue
      pushEntry(name, rec.shap_value ?? rec.impact ?? rec.value)
    }
  } else if (root.top_features && typeof root.top_features === "object") {
    for (const [key, val] of Object.entries(root.top_features as Record<string, unknown>)) {
      pushEntry(key, val)
    }
  } else {
    // Flat Record<string, number | { shap_value }>
    const skipKeys = new Set(["base_value", "expected_value", "summary", "shap_summary", "model_version"])
    for (const [key, val] of Object.entries(root)) {
      if (skipKeys.has(key)) continue
      pushEntry(key, val)
    }
  }

  return Array.from(entriesByLabel.entries())
    .map(([label, value]) => ({ label, value }))
    .sort((a, b) => Math.abs(b.value) - Math.abs(a.value))
}
