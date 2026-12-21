import { useState, useEffect } from "react"
import { useAuth } from "@/context/AuthContext"
import { GlassCard } from "@/components/ui/GlassCard"
import { User, Sliders, Cpu, Check, Info } from "lucide-react"
import { RISK_THRESHOLDS } from "@/lib/utils"

const PREFS_STORAGE_KEY = "payguard_client_prefs"

interface ClientPrefs {
  alertsEnabled: boolean
  compactLedger: boolean
}

const DEFAULT_PREFS: ClientPrefs = {
  alertsEnabled: true,
  compactLedger: false,
}

function loadPrefs(): ClientPrefs {
  try {
    const raw = localStorage.getItem(PREFS_STORAGE_KEY)
    if (!raw) return DEFAULT_PREFS
    const parsed = JSON.parse(raw)
    return {
      alertsEnabled: typeof parsed.alertsEnabled === "boolean" ? parsed.alertsEnabled : true,
      compactLedger: typeof parsed.compactLedger === "boolean" ? parsed.compactLedger : false,
    }
  } catch {
    return DEFAULT_PREFS
  }
}

export default function SettingsPage() {
  const { user } = useAuth()

  const [threshold, setThreshold] = useState<number>(RISK_THRESHOLDS.FRAUD)
  const [alertsEnabled, setAlertsEnabled] = useState<boolean>(() => loadPrefs().alertsEnabled)
  const [compactLedger, setCompactLedger] = useState<boolean>(() => loadPrefs().compactLedger)
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    const prefs: ClientPrefs = { alertsEnabled, compactLedger }
    try {
      localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(prefs))
    } catch {
      // Ignore storage quota errors
    }
  }, [alertsEnabled, compactLedger])

  const handleSave = () => {
    const prefs: ClientPrefs = { alertsEnabled, compactLedger }
    try {
      localStorage.setItem(PREFS_STORAGE_KEY, JSON.stringify(prefs))
    } catch {
      // Ignore storage quota errors
    }
    setSaved(true)
    window.setTimeout(() => setSaved(false), 2000)
  }

  return (
    <div className="flex flex-col gap-8 max-w-[1500px] mx-auto animate-fadeIn">
      {/* ── Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="w-1.5 h-1.5 rounded-full bg-pg-accent" />
            <span className="text-[11px] font-semibold text-pg-accent tracking-wider uppercase">
              Engine Governance
            </span>
            <span className="text-pg-text-muted">·</span>
            <span className="text-[11px] text-pg-text-muted font-medium">System Policies</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-pg-text-white">
            System & Model Configuration
          </h1>
          <p className="text-[13px] text-pg-text-muted mt-1">
            Manage client display preferences and inspect server-enforced risk thresholds.
          </p>
        </div>

        <button
          type="button"
          onClick={handleSave}
          className="ios-glass-button-primary px-4 py-1.5 text-[12px] flex items-center gap-2 cursor-pointer"
        >
          {saved ? (
            <>
              <Check className="w-3.5 h-3.5" strokeWidth={1.75} />
              <span>Preferences Saved Locally</span>
            </>
          ) : (
            <span>Save Local Preferences</span>
          )}
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Profile Card */}
        <div className="lg:col-span-4 flex flex-col gap-6">
          <GlassCard className="flex flex-col gap-5">
            <div className="flex items-center gap-3 pb-4 border-b border-pg-border">
              <div className="w-9 h-9 rounded-lg bg-pg-accent-soft border border-pg-accent/25 text-pg-accent flex items-center justify-center font-medium">
                <User className="w-4 h-4" strokeWidth={1.75} />
              </div>
              <div className="min-w-0">
                <div className="text-[14px] font-semibold text-pg-text-white truncate">
                  {user?.name || "Operator"}
                </div>
                <div className="text-[11px] text-pg-text-muted truncate">
                  {user?.email || "—"}
                </div>
              </div>
            </div>

            <div className="space-y-3 text-[13px]">
              <div>
                <span className="text-pg-text-muted text-[11px] uppercase tracking-wider font-medium block mb-1">
                  Security Clearance
                </span>
                <span className="inline-block px-2.5 py-0.5 rounded-full bg-pg-accent-soft text-pg-accent border border-pg-accent/25 text-[11px] font-medium uppercase tracking-wider">
                  {user?.role || "user"}
                </span>
              </div>

              <div>
                <span className="text-pg-text-muted text-[11px] uppercase tracking-wider font-medium block mb-1">
                  Organization
                </span>
                <span className="font-medium text-pg-text-bright">PayGuard Global Sentinel</span>
              </div>

              <div>
                <span className="text-pg-text-muted text-[11px] uppercase tracking-wider font-medium block mb-1">
                  Operational Node
                </span>
                <span className="font-mono text-[12px] text-pg-text-bright">ap-south-mumbai-01</span>
              </div>
            </div>
          </GlassCard>

          {/* Engine Platform Specs */}
          <GlassCard className="flex flex-col gap-4">
            <div className="flex items-center gap-2 pb-3 border-b border-pg-border">
              <Cpu className="w-4 h-4 text-pg-accent" strokeWidth={1.75} />
              <h3 className="text-[13px] font-semibold text-pg-text-white">Engine Specifications</h3>
            </div>

            <div className="space-y-3 text-[12px]">
              <div className="flex justify-between py-1 border-b border-pg-border/50">
                <span className="text-pg-text-muted">Detection Engine:</span>
                <span className="font-medium text-pg-text-bright">PayGuard Core v2.4</span>
              </div>
              <div className="flex justify-between py-1 border-b border-pg-border/50">
                <span className="text-pg-text-muted">Explainability:</span>
                <span className="font-medium text-pg-text-bright">TreeSHAP Attribution</span>
              </div>
              <div className="flex justify-between py-1 border-b border-pg-border/50">
                <span className="text-pg-text-muted">Review Cutoff:</span>
                <span className="font-mono text-pg-amber font-medium">&gt;= {RISK_THRESHOLDS.REVIEW}</span>
              </div>
              <div className="flex justify-between py-1">
                <span className="text-pg-text-muted">Block Cutoff:</span>
                <span className="font-mono text-pg-red font-medium">&gt;= {RISK_THRESHOLDS.FRAUD}</span>
              </div>
            </div>
          </GlassCard>
        </div>

        {/* Policy & Sensitivity Controls */}
        <div className="lg:col-span-8 flex flex-col gap-6">
          <GlassCard className="flex flex-col gap-6">
            <div className="flex items-center gap-2 pb-4 border-b border-pg-border">
              <Sliders className="w-4 h-4 text-pg-accent" strokeWidth={1.75} />
              <div>
                <h3 className="text-[15px] font-semibold text-pg-text-white">
                  Fraud Threshold Governance
                </h3>
                <p className="text-[12px] text-pg-text-muted">
                  Reference cutoff alignment and browser-local console preferences.
                </p>
              </div>
            </div>

            {/* Server threshold info notice */}
            <div className="p-3.5 rounded-xl bg-pg-accent-soft border border-pg-accent/25 text-[12px] text-pg-text-bright flex items-start gap-2.5">
              <Info className="w-4 h-4 text-pg-accent shrink-0 mt-0.5" />
              <p className="leading-relaxed">
                The authoritative blocking threshold is enforced server-side by the{" "}
                <code className="font-mono px-1.5 py-0.5 rounded bg-pg-surface-2 border border-pg-border text-[11px]">
                  FRAUD_BLOCK_THRESHOLD
                </code>{" "}
                environment variable (default <strong className="font-mono">{RISK_THRESHOLDS.FRAUD}</strong>).
                Changes below only persist your local console notification and display preferences in this browser.
              </p>
            </div>

            {/* Reference Cutoff Slider */}
            <div className="space-y-3 p-4 rounded-xl bg-pg-surface-2/60 border border-pg-border">
              <div className="flex items-center justify-between gap-4">
                <div>
                  <label
                    htmlFor="threshold-reference"
                    className="text-[13px] font-medium text-pg-text-bright"
                  >
                    Block Cutoff Reference Score
                  </label>
                  <p className="text-[11px] text-pg-text-muted mt-0.5">
                    Server default is {RISK_THRESHOLDS.FRAUD}/100 (review starts at {RISK_THRESHOLDS.REVIEW}/100).
                  </p>
                </div>
                <div className="text-2xl font-semibold font-mono text-pg-red shrink-0">
                  {threshold} / 100
                </div>
              </div>

              <input
                id="threshold-reference"
                type="range"
                min="25"
                max="90"
                value={threshold}
                onChange={(e) => setThreshold(parseInt(e.target.value, 10))}
                className="w-full accent-pg-accent cursor-pointer h-1.5 bg-pg-surface-3 rounded-lg"
              />

              <div className="flex justify-between text-[11px] text-pg-text-muted font-mono pt-1">
                <span>25 (Review Floor)</span>
                <span>{RISK_THRESHOLDS.FRAUD} (Backend Default)</span>
                <span>90 (Permissive)</span>
              </div>
            </div>

            {/* Client Notification & Display Toggles */}
            <div className="space-y-3">
              <div className="flex items-center justify-between p-4 rounded-xl bg-pg-surface-2/60 border border-pg-border gap-4">
                <div>
                  <div className="text-[13px] font-medium text-pg-text-bright">
                    Real-Time Alert Notifications
                  </div>
                  <div className="text-[11px] text-pg-text-muted">
                    Show visual alerts in this browser when high-risk anomalies are returned.
                  </div>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={alertsEnabled}
                  aria-label="Toggle real-time alert notifications"
                  onClick={() => setAlertsEnabled((prev) => !prev)}
                  className={`w-10 h-5 rounded-full transition-all duration-200 relative cursor-pointer shrink-0 ${
                    alertsEnabled ? "bg-pg-accent" : "bg-pg-surface-3 border border-pg-border"
                  }`}
                >
                  <span
                    className={`block w-3.5 h-3.5 rounded-full bg-white shadow-sm transition-transform ${
                      alertsEnabled ? "translate-x-5" : "translate-x-0.5"
                    }`}
                  />
                </button>
              </div>

              <div className="flex items-center justify-between p-4 rounded-xl bg-pg-surface-2/60 border border-pg-border gap-4">
                <div>
                  <div className="text-[13px] font-medium text-pg-text-bright">
                    Compact Ledger Density
                  </div>
                  <div className="text-[11px] text-pg-text-muted">
                    Persist compact table spacing preferences in local browser storage.
                  </div>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={compactLedger}
                  aria-label="Toggle compact ledger density"
                  onClick={() => setCompactLedger((prev) => !prev)}
                  className={`w-10 h-5 rounded-full transition-all duration-200 relative cursor-pointer shrink-0 ${
                    compactLedger ? "bg-pg-accent" : "bg-pg-surface-3 border border-pg-border"
                  }`}
                >
                  <span
                    className={`block w-3.5 h-3.5 rounded-full bg-white shadow-sm transition-transform ${
                      compactLedger ? "translate-x-5" : "translate-x-0.5"
                    }`}
                  />
                </button>
              </div>
            </div>
          </GlassCard>
        </div>
      </div>
    </div>
  )
}
