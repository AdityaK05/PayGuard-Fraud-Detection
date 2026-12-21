import { useState, useCallback, useRef, Fragment, type KeyboardEvent } from "react"
import {
  Upload,
  FileText,
  ChevronDown,
  ChevronUp,
  Loader2,
  Zap,
  Sliders,
  Sparkles,
  FileSpreadsheet,
  RefreshCw,
} from "lucide-react"
import { GlassCard } from "@/components/ui/GlassCard"
import { RiskBadge } from "@/components/ui/RiskBadge"
import { ShapBreakdown } from "@/components/ui/ShapBreakdown"
import api, { extractApiError } from "@/lib/api"
import { getRiskColorClass, getRiskLevelLabel } from "@/lib/utils"

interface ParsedTransaction {
  payment_type: string
  amount: number
  merchant_category: string
  merchant_id: string
  location_city: string
  location_lat: number
  location_lng: number
  device_type: string
  ip_address: string
  os_type: string
  bank_name: string
  timestamp?: string
}

interface PredictionResult {
  transaction_id: string
  fraud_probability: number
  risk_score: number
  risk_level: string
  prediction: string
  confidence: number
  is_anomaly: boolean
  anomaly_score: number
  shap_explanation?: unknown
  shap_summary?: string | null
  timestamp: string
}

interface BatchSummary {
  total_analyzed: number
  total_approved: number
  total_blocked: number
  total_flagged: number
  avg_risk_score: number
  max_risk_score: number
  fraud_rate: number
}

const MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024 // 10 MB
const MAX_PDF_PAGES = 50
const MAX_BATCH_ROWS = 500

const CATEGORY_OPTIONS = [
  { value: "food_delivery", label: "Food Delivery" },
  { value: "grocery", label: "Grocery & Supermarkets" },
  { value: "fashion", label: "Fashion & Apparel" },
  { value: "electronics", label: "Electronics" },
  { value: "utilities", label: "Utilities & Bills" },
  { value: "travel", label: "Travel & Aviation" },
  { value: "fuel", label: "Fuel & Transport" },
  { value: "healthcare", label: "Healthcare & Pharmacy" },
  { value: "entertainment", label: "Entertainment & Media" },
  { value: "education", label: "Education" },
  { value: "jewellery", label: "Jewellery & Luxury" },
  { value: "real_estate", label: "Real Estate" },
  { value: "insurance", label: "Insurance" },
  { value: "gaming", label: "Gaming" },
  { value: "charity", label: "Charity & Donations" },
  { value: "crypto", label: "Crypto & Digital Assets" },
  { value: "betting", label: "Betting & Wagering" },
] as const

const DEFAULT_VALUES = {
  payment_type: "p2m",
  location_lat: 19.076,
  location_lng: 72.877,
  device_type: "android",
  ip_address: "192.168.1.10",
  os_type: "android_14",
  bank_name: "HDFC",
  merchant_id: "MERCH_DEMO_01",
  merchant_category: "food_delivery",
  location_city: "Mumbai",
}

const PRESET_DEMOS = [
  {
    name: "Legitimate Dinner Order",
    desc: "₹450 food delivery in Mumbai at 7:30 PM from regular phone",
    data: {
      amount: 450,
      merchant_category: "food_delivery",
      merchant_id: "SWIGGY_BLR_09",
      payment_type: "p2m",
      location_city: "Mumbai",
      location_lat: 19.076,
      location_lng: 72.877,
      device_type: "android",
      ip_address: "103.21.124.50",
      os_type: "android_14",
      bank_name: "HDFC",
      timestamp: "2026-10-26T19:30:00.000Z",
    },
  },
  {
    name: "Late-Night Luxury Electronics",
    desc: "₹85,000 electronics purchase at 3:15 AM from unusual device",
    data: {
      amount: 85000,
      merchant_category: "electronics",
      merchant_id: "CHROME_APPLE_DEL",
      payment_type: "ecommerce",
      location_city: "Delhi",
      location_lat: 28.613,
      location_lng: 77.209,
      device_type: "web",
      ip_address: "198.51.100.44",
      os_type: "windows",
      bank_name: "SBI",
      timestamp: "2026-10-26T03:15:00.000Z",
    },
  },
  {
    name: "Mid-Value P2P Transfer",
    desc: "₹14,500 peer-to-peer utility settlement during afternoon",
    data: {
      amount: 14500,
      merchant_category: "utilities",
      merchant_id: "UPI_FRIEND_TRANSFER",
      payment_type: "p2p",
      location_city: "Bangalore",
      location_lat: 12.971,
      location_lng: 77.594,
      device_type: "ios",
      ip_address: "49.207.210.88",
      os_type: "ios_17",
      bank_name: "ICICI",
      timestamp: "2026-10-26T15:20:00.000Z",
    },
  },
]

const MONTH_MAP: Record<string, number> = {
  jan: 0,
  feb: 1,
  mar: 2,
  apr: 3,
  may: 4,
  jun: 5,
  jul: 6,
  aug: 7,
  sep: 8,
  oct: 9,
  nov: 10,
  dec: 11,
}

function inferCategory(desc: string): string {
  const lower = desc.toLowerCase()
  if (/bet|casino|dream11|rummy|wager|poker|fantasy/.test(lower)) return "betting"
  if (/crypto|digital asset|bitcoin|ethereum|web3|binance|wazirx|coindcx/.test(lower)) return "crypto"
  if (/jewel|gold|tanishq|caratlane|geneva|luxury watch/.test(lower)) return "jewellery"
  if (/real estate|brokerage|rent|housing|property|nobroker/.test(lower)) return "real_estate"
  if (/insurance|lic|policy|premium|acko|digit/.test(lower)) return "insurance"
  if (/charity|donation|ngo|ketto|milaap|relief/.test(lower)) return "charity"
  if (/steam|playstation|xbox|valorant|gaming|pubg|bgmi/.test(lower)) return "gaming"
  if (/school|college|tuition|course|udemy|coursera|education|byju|fees/.test(lower)) return "education"
  if (/swiggy(?!.*instamart)|zomato|food|restaurant|cafe|dining|domino|mcdonald/.test(lower)) return "food_delivery"
  if (/dmart|bigbasket|instamart|zepto|blinkit|reliance fresh|reliance smart|more supermarket|grocery|freshtohome|stores/.test(lower)) return "grocery"
  if (/electric|bescom|airtel|jio|bsnl|broadband|fiber|recharge|postpaid|bill|tax|bbmp|gas|water/.test(lower)) return "utilities"
  if (/fuel|petrol|diesel|indian oil|shell|hpcl|bpcl|fastag/.test(lower)) return "fuel"
  if (/uber|ola|rapido|metro|bmrcl|flight|travel|irctc|indigo|makemytrip|air/.test(lower)) return "travel"
  if (/apollo|pharmacy|hospital|medical|health|clinic|1mg|pharmeasy/.test(lower)) return "healthcare"
  if (/myntra|ajio|zara|fashion|apparel|clothing|nykaa/.test(lower)) return "fashion"
  if (/netflix|bookmyshow|google play|cult\.fit|entertainment|spotify|prime|hotstar/.test(lower)) return "entertainment"
  if (/amazon|flipkart|croma|ikea|decathlon|urban company|shopping|wire|international|apple/.test(lower)) return "electronics"
  return "electronics"
}

/** Parse numeric money strings like "₹1,250.00", "-450.50", "(1,200.00)" safely */
function parseMoneyValue(raw: string): number | null {
  const trimmed = raw.trim()
  if (!trimmed) return null
  const isParenNegative = /^\(.*\)$/.test(trimmed)
  const cleaned = trimmed.replace(/[^0-9.-]+/g, "")
  if (!cleaned || cleaned === "-" || cleaned === ".") return null
  const parsed = parseFloat(cleaned)
  if (!Number.isFinite(parsed)) return null
  return isParenNegative ? -Math.abs(parsed) : parsed
}

/** Parse date/datetime strings including DD/MM/YYYY, DD-Oct-YYYY, and YYYY-MM-DD */
function parseStatementDate(raw: string): string | null {
  if (!raw) return null
  const trimmed = raw.trim()

  const dtMatch = trimmed.match(
    /\b(\d{1,2})[-/]([A-Za-z]{3}|\d{1,2})[-/](\d{4})(?:\s+(\d{1,2}):(\d{2}))?\b/
  )
  if (dtMatch) {
    const day = parseInt(dtMatch[1], 10)
    const monToken = dtMatch[2].toLowerCase()
    const month = monToken in MONTH_MAP ? MONTH_MAP[monToken] : parseInt(monToken, 10) - 1
    const year = parseInt(dtMatch[3], 10)
    const hour = dtMatch[4] ? parseInt(dtMatch[4], 10) : 12
    const minute = dtMatch[5] ? parseInt(dtMatch[5], 10) : 0
    if (month >= 0 && month <= 11 && day >= 1 && day <= 31 && year >= 1990 && year <= 2100) {
      const d = new Date(Date.UTC(year, month, day, hour, minute, 0))
      if (!isNaN(d.getTime())) return d.toISOString()
    }
  }

  const isoDateMatch = trimmed.match(/\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T\s](\d{1,2}):(\d{2}))?\b/)
  if (isoDateMatch) {
    const year = parseInt(isoDateMatch[1], 10)
    const month = parseInt(isoDateMatch[2], 10) - 1
    const day = parseInt(isoDateMatch[3], 10)
    const hour = isoDateMatch[4] ? parseInt(isoDateMatch[4], 10) : 12
    const minute = isoDateMatch[5] ? parseInt(isoDateMatch[5], 10) : 0
    const d = new Date(Date.UTC(year, month, day, hour, minute, 0))
    if (!isNaN(d.getTime())) return d.toISOString()
  }

  const fallback = new Date(trimmed)
  if (!isNaN(fallback.getTime())) return fallback.toISOString()
  return null
}

/** RFC-4180 compliant CSV tokenizer supporting quoted fields, commas, and escaped quotes */
function tokenizeCSV(content: string): string[][] {
  const rows: string[][] = []
  let currentRow: string[] = []
  let currentField = ""
  let inQuotes = false

  // Strip UTF-8 BOM if present
  const text = content.charCodeAt(0) === 0xfeff ? content.slice(1) : content

  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    const next = text[i + 1]

    if (inQuotes) {
      if (ch === '"' && next === '"') {
        currentField += '"'
        i++
      } else if (ch === '"') {
        inQuotes = false
      } else {
        currentField += ch
      }
      continue
    }

    if (ch === '"') {
      inQuotes = true
    } else if (ch === ",") {
      currentRow.push(currentField.trim())
      currentField = ""
    } else if (ch === "\r" && next === "\n") {
      currentRow.push(currentField.trim())
      if (currentRow.some((cell) => cell.length > 0)) rows.push(currentRow)
      currentRow = []
      currentField = ""
      i++
    } else if (ch === "\n" || ch === "\r") {
      currentRow.push(currentField.trim())
      if (currentRow.some((cell) => cell.length > 0)) rows.push(currentRow)
      currentRow = []
      currentField = ""
    } else {
      currentField += ch
    }
  }

  currentRow.push(currentField.trim())
  if (currentRow.some((cell) => cell.length > 0)) rows.push(currentRow)

  return rows
}

function getHeaderValue(row: Record<string, string>, aliases: string[]): string {
  for (const key of aliases) {
    if (key in row && row[key]) return row[key]
  }
  return ""
}

function isChunkLoadError(err: unknown): boolean {
  const message =
    err instanceof Error ? err.message : typeof err === "string" ? err : String(err ?? "")
  const name = err instanceof Error ? err.name : ""
  return (
    name === "ChunkLoadError" ||
    /failed to fetch dynamically imported module|importing a module script failed|chunkloaderror|loading chunk/i.test(
      message
    )
  )
}

function parseCSVContent(content: string): ParsedTransaction[] {
  const table = tokenizeCSV(content)
  if (table.length < 2) return []

  const headers = table[0].map((h) => h.trim().toLowerCase().replace(/\s+/g, " "))
  const transactions: ParsedTransaction[] = []

  const AMOUNT_ALIASES = ["amount", "txn_amount", "txn amount", "transaction_amount", "transaction amount", "amt"]
  const DEBIT_ALIASES = ["withdrawal", "withdrawal amt", "withdrawal amt.", "withdrawal amount", "debit", "debit amount", "debit amt", "dr"]
  const CREDIT_ALIASES = ["deposit", "deposit amt", "deposit amt.", "deposit amount", "credit", "credit amount", "credit amt", "cr"]
  const DESC_ALIASES = ["narration", "description", "particulars", "remarks", "merchant", "merchant_id", "payee"]
  const DATE_ALIASES = ["timestamp", "date", "txn_date", "txn date", "transaction date", "value date", "posting date"]
  const MODE_ALIASES = ["payment_type", "type", "mode", "channel", "method"]
  const CAT_ALIASES = ["merchant_category", "category", "cat"]

  for (let i = 1; i < table.length; i++) {
    const values = table[i]
    if (values.length < 2) continue

    const row: Record<string, string> = {}
    headers.forEach((h, idx) => {
      row[h] = values[idx] || ""
    })

    const rawAmount = getHeaderValue(row, AMOUNT_ALIASES)
    const rawDebit = getHeaderValue(row, DEBIT_ALIASES)
    const rawCredit = getHeaderValue(row, CREDIT_ALIASES)

    let amount: number | null = null
    if (rawAmount) {
      const parsed = parseMoneyValue(rawAmount)
      if (parsed !== null && parsed !== 0) {
        amount = Math.abs(parsed)
      }
    } else {
      const debitVal = rawDebit ? parseMoneyValue(rawDebit) : null
      const creditVal = rawCredit ? parseMoneyValue(rawCredit) : null
      if (debitVal !== null && debitVal !== 0) {
        amount = Math.abs(debitVal)
      } else if (creditVal !== null && creditVal !== 0) {
        amount = Math.abs(creditVal)
      }
    }

    if (amount === null || !Number.isFinite(amount) || amount <= 0 || amount > 10000000) {
      continue
    }

    const description = getHeaderValue(row, DESC_ALIASES)
    const explicitCat = getHeaderValue(row, CAT_ALIASES).toLowerCase()
    const merchantCategory = explicitCat || (description ? inferCategory(description) : DEFAULT_VALUES.merchant_category)
    const merchantId =
      row["merchant_id"] ||
      description
        .toUpperCase()
        .replace(/[^A-Z0-9]+/g, "_")
        .replace(/^_+|_+$/g, "")
        .slice(0, 24) ||
      DEFAULT_VALUES.merchant_id

    const rawMode = getHeaderValue(row, MODE_ALIASES).toLowerCase()
    const paymentType =
      rawMode === "upi" || rawMode === "qr"
        ? "p2m"
        : rawMode === "imps" || rawMode === "neft" || rawMode === "rtgs" || rawMode === "wire"
        ? "p2p"
        : rawMode || DEFAULT_VALUES.payment_type

    const rawDate = getHeaderValue(row, DATE_ALIASES)
    const timestamp = parseStatementDate(rawDate) || new Date().toISOString()

    const lat = parseFloat(row["location_lat"] || row["lat"] || "")
    const lng = parseFloat(row["location_lng"] || row["lng"] || "")

    transactions.push({
      payment_type: paymentType,
      amount,
      merchant_category: merchantCategory,
      merchant_id: merchantId,
      location_city: row["location_city"] || row["city"] || DEFAULT_VALUES.location_city,
      location_lat: Number.isFinite(lat) ? lat : DEFAULT_VALUES.location_lat,
      location_lng: Number.isFinite(lng) ? lng : DEFAULT_VALUES.location_lng,
      device_type: row["device_type"] || row["device"] || DEFAULT_VALUES.device_type,
      ip_address: row["ip_address"] || row["ip"] || DEFAULT_VALUES.ip_address,
      os_type: row["os_type"] || row["os"] || DEFAULT_VALUES.os_type,
      bank_name: row["bank_name"] || row["bank"] || DEFAULT_VALUES.bank_name,
      timestamp,
    })
  }
  return transactions
}

const PDF_SKIP_RE =
  /transaction history|statement period|account number|merchant \/ description|opening balance|closing balance|total debits|total credits|available balance|credit limit|\bb\/f\b|\bc\/f\b|mock \/ synthetic/i

export default function BatchScanPage() {
  const [activeTab, setActiveTab] = useState<"simulator" | "batch">("simulator")

  // Simulator State
  const [simForm, setSimForm] = useState<ParsedTransaction>({
    amount: 850,
    merchant_category: "food_delivery",
    merchant_id: "ZOMATO_MUMBAI",
    payment_type: "p2m",
    location_city: "Mumbai",
    location_lat: 19.076,
    location_lng: 72.877,
    device_type: "android",
    ip_address: "192.168.1.10",
    os_type: "android_14",
    bank_name: "HDFC",
    timestamp: new Date().toISOString(),
  })
  const [simResult, setSimResult] = useState<PredictionResult | null>(null)
  const [simLoading, setSimLoading] = useState(false)
  const [simError, setSimError] = useState("")
  const simReqIdRef = useRef(0)

  // Batch Scanner State
  const [parsedData, setParsedData] = useState<ParsedTransaction[]>([])
  const [results, setResults] = useState<PredictionResult[]>([])
  const [summary, setSummary] = useState<BatchSummary | null>(null)
  const [batchLoading, setBatchLoading] = useState(false)
  const [parsing, setParsing] = useState(false)
  const [error, setError] = useState("")
  const [chunkStale, setChunkStale] = useState(false)
  const [fileName, setFileName] = useState("")
  const [expandedRow, setExpandedRow] = useState<string | null>(null)
  const [dragActive, setDragActive] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)

  // ── Simulator Run (with validation + stale-response guard) ──
  const runSimulator = async (overrideData?: ParsedTransaction) => {
    const isPreset = overrideData !== undefined
    const payload: ParsedTransaction = isPreset
      ? { ...overrideData }
      : { ...simForm, timestamp: new Date().toISOString() }

    if (!Number.isFinite(payload.amount) || payload.amount <= 0) {
      setSimError("Please enter a valid transaction amount greater than ₹0.")
      return
    }

    const reqId = ++simReqIdRef.current
    setSimLoading(true)
    setSimError("")
    try {
      const { data } = await api.post<PredictionResult>("/predict", payload)
      if (reqId !== simReqIdRef.current) return
      setSimResult(data)
    } catch (err: any) {
      if (reqId !== simReqIdRef.current) return
      setSimError(extractApiError(err, "Simulation failed. Please verify API connection."))
    } finally {
      if (reqId === simReqIdRef.current) {
        setSimLoading(false)
      }
    }
  }

  // ── File Handlers ───────────────────────────────────────────
  const handleFile = useCallback(async (file: File) => {
    setError("")
    setChunkStale(false)
    setResults([])
    setSummary(null)
    setExpandedRow(null)

    if (file.size > MAX_FILE_SIZE_BYTES) {
      setError(
        `File exceeds the 10 MB limit (${(file.size / (1024 * 1024)).toFixed(1)} MB). Please upload a smaller statement.`
      )
      return
    }

    setParsing(true)
    setFileName(file.name)

    try {
      let transactions: ParsedTransaction[] = []
      const ext = file.name.split(".").pop()?.toLowerCase()

      if (ext === "csv") {
        const text = await file.text()
        transactions = parseCSVContent(text)
      } else if (ext === "pdf") {
        if (typeof (Promise as any).try !== "function") {
          ;(Promise as any).try = function (fn: any, ...args: any[]) {
            return new Promise((resolve) => resolve(fn(...args)))
          }
        }
        const pdfjsLib = await import("pdfjs-dist")
        try {
          pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
            "pdfjs-dist/build/pdf.worker.min.mjs",
            import.meta.url
          ).toString()
        } catch {
          // Fallback if URL resolution fails
        }

        const arrayBuffer = await file.arrayBuffer()
        const pdf = await pdfjsLib.getDocument({ data: arrayBuffer }).promise

        if (pdf.numPages > MAX_PDF_PAGES) {
          setError(
            `PDF has ${pdf.numPages} pages, which exceeds the ${MAX_PDF_PAGES}-page limit. Please export a shorter date range.`
          )
          setParsing(false)
          return
        }

        const visualRows: string[] = []
        for (let i = 1; i <= pdf.numPages; i++) {
          const page = await pdf.getPage(i)
          const textContent = await page.getTextContent()
          const rowBuckets: { y: number; items: { x: number; str: string }[] }[] = []

          for (const item of textContent.items as any[]) {
            if (!item || typeof item.str !== "string" || !item.str.trim()) continue
            const y = Math.round((item.transform?.[5] ?? 0) / 4) * 4
            const x = item.transform?.[4] ?? 0
            let bucket = rowBuckets.find((b) => Math.abs(b.y - y) <= 4)
            if (!bucket) {
              bucket = { y, items: [] }
              rowBuckets.push(bucket)
            }
            bucket.items.push({ x, str: item.str.trim() })
          }

          rowBuckets.sort((a, b) => b.y - a.y)
          for (const bucket of rowBuckets) {
            bucket.items.sort((a, b) => a.x - b.x)
            visualRows.push(bucket.items.map((it) => it.str).join(" | "))
          }
        }

        const currencyAmountGlobalRe = /(?:₹|Rs\.?|INR|\$)\s*(-?[\d,]+(?:\.\d{1,2})?)/gi
        const decimalAmountGlobalRe = /\b(-?\d{1,3}(?:,\d{2,3})*\.\d{2})\b/g

        for (let idx = 0; idx < visualRows.length; idx++) {
          const rawRow = visualRows[idx]
          const lower = rawRow.toLowerCase()

          // Skip headers, footers, metadata, and summary/balance rows
          if (PDF_SKIP_RE.test(lower)) {
            continue
          }

          // Collect all monetary values on the row and avoid grabbing the trailing running balance
          const currencyMatches = Array.from(rawRow.matchAll(currencyAmountGlobalRe))
          const decimalMatches = Array.from(rawRow.matchAll(decimalAmountGlobalRe))
          const candidates = (currencyMatches.length > 0 ? currencyMatches : decimalMatches)
            .map((m) => parseMoneyValue(m[1] || ""))
            .filter((val): val is number => val !== null && Math.abs(val) > 0 && Math.abs(val) < 10000000)

          if (candidates.length === 0) continue

          // When 2+ amounts appear (e.g., transaction amount + running balance), take the first non-zero value
          const amt = Math.abs(candidates[0])
          if (!Number.isFinite(amt) || amt <= 0 || amt >= 10000000) continue

          const parts = rawRow.split("|").map((p) => p.trim()).filter(Boolean)
          const descRaw = parts.length >= 3 ? parts[1] : rawRow
          const modeRaw = (parts.length >= 3 ? parts[2] : "").toLowerCase()
          const descLower = descRaw.toLowerCase()

          // Support both date+time and date-only rows
          const txTimestamp = parseStatementDate(rawRow) || new Date().toISOString()

          const isInternational =
            /international|wire|geneva|milan|dubai|foreign|offshore|pacific mercantile|northstar/.test(
              descLower
            ) || modeRaw === "wire"
          const isCrypto = /crypto|digital asset/.test(descLower)
          const isSuspiciousRow = isInternational || isCrypto || amt >= 100000

          const paymentType =
            modeRaw === "upi"
              ? isCrypto
                ? "ecommerce"
                : "p2m"
              : modeRaw === "wire"
              ? "p2p"
              : modeRaw === "card"
              ? isSuspiciousRow
                ? "ecommerce"
                : "p2m"
              : amt > 15000
              ? "p2p"
              : "p2m"

          const merchantId =
            descRaw
              .toUpperCase()
              .replace(/[^A-Z0-9]+/g, "_")
              .replace(/^_+|_+$/g, "")
              .slice(0, 24) || DEFAULT_VALUES.merchant_id

          transactions.push({
            ...DEFAULT_VALUES,
            amount: amt,
            payment_type: paymentType,
            merchant_category: inferCategory(descLower),
            merchant_id: merchantId,
            location_city: isInternational ? "Dubai / Foreign" : "Bangalore",
            location_lat: isInternational ? 25.2048 : 12.9716,
            location_lng: isInternational ? 55.2708 : 77.5946,
            device_type: isSuspiciousRow ? "web" : "android",
            os_type: isSuspiciousRow ? "windows" : "android_14",
            ip_address: isSuspiciousRow ? "185.220.10.5" : `103.21.${idx % 20}.1`,
            timestamp: txTimestamp,
          })
        }
      } else {
        setError(`Unsupported file format .${ext}. Please upload a CSV or PDF file.`)
        setParsing(false)
        return
      }

      if (transactions.length === 0) {
        setError("No valid transaction records detected in the document.")
        setParsing(false)
        return
      }

      setParsedData(transactions.slice(0, MAX_BATCH_ROWS))
    } catch (err: any) {
      if (isChunkLoadError(err)) {
        setChunkStale(true)
        setError(
          "The PDF parser module was updated since this page loaded. Reload to get the latest version."
        )
      } else {
        setError(`Failed to read document: ${err?.message || "Unknown error"}`)
      }
    } finally {
      setParsing(false)
    }
  }, [])

  const loadSampleBatch = (count = 15, attack = false) => {
    const banks = ["HDFC", "SBI", "ICICI", "Axis", "Kotak"]
    const cities = ["Mumbai", "Delhi", "Bangalore", "Pune", "Hyderabad", "Chennai", "Kolkata"]
    const sample: ParsedTransaction[] = []

    const safeProfiles = [
      { cat: "food_delivery", minAmt: 60, maxAmt: 450, type: "p2m", hourRange: [9, 14], device: "android", os: "android_14" },
      { cat: "grocery", minAmt: 450, maxAmt: 2800, type: "p2m", hourRange: [11, 20], device: "android", os: "android_14" },
      { cat: "fashion", minAmt: 1200, maxAmt: 5400, type: "p2m", hourRange: [14, 21], device: "ios", os: "ios_17" },
      { cat: "utilities", minAmt: 1500, maxAmt: 4200, type: "bill_payment", hourRange: [10, 18], device: "android", os: "android_14" },
      { cat: "travel", minAmt: 2400, maxAmt: 8500, type: "p2m", hourRange: [12, 19], device: "ios", os: "ios_17" },
      { cat: "healthcare", minAmt: 220, maxAmt: 1800, type: "p2m", hourRange: [10, 20], device: "android", os: "android_14" },
      { cat: "entertainment", minAmt: 200, maxAmt: 2000, type: "p2m", hourRange: [18, 22], device: "android", os: "android_14" },
    ]

    const attackProfiles = [
      { cat: "electronics", amt: 68500, type: "ecommerce", city: "Dubai / Foreign", lat: 25.204, lng: 55.27, dev: "web", os: "windows", ip: "185.220.10.5", hour: 3, merch: "UNVERIFIED_INTL_TECH" },
      { cat: "crypto", amt: 94000, type: "ecommerce", city: "Dubai / Foreign", lat: 25.204, lng: 55.27, dev: "web", os: "linux", ip: "185.100.12.8", hour: 2, merch: "OFFSHORE_CRYPTO_GATE" },
      { cat: "real_estate", amt: 145000, type: "p2p", city: "Moscow", lat: 55.75, lng: 37.61, dev: "web", os: "windows", ip: "194.26.29.14", hour: 4, merch: "SUSPECT_ACCT_DRAIN" },
      { cat: "betting", amt: 52000, type: "ecommerce", city: "Jaipur", lat: 26.91, lng: 75.78, dev: "web", os: "windows", ip: "185.220.1.99", hour: 1, merch: "UNVERIFIED_MERCH_NIGHT" },
      { cat: "jewellery", amt: 86500, type: "p2p", city: "Pune", lat: 18.52, lng: 73.85, dev: "android", os: "android_14", ip: "103.21.44.12", hour: 23, merch: "PEER_TRANSFER_LATE" },
    ]

    for (let i = 0; i < count; i++) {
      const isAttackIndex = attack && i % 3 === 0
      const attackCase = isAttackIndex ? attackProfiles[Math.floor(i / 3) % attackProfiles.length] : null

      if (attackCase) {
        const d = new Date()
        d.setHours(attackCase.hour, Math.floor(Math.random() * 59), 0, 0)
        sample.push({
          payment_type: attackCase.type,
          amount: attackCase.amt + Math.floor((Math.random() - 0.5) * 4000),
          merchant_category: attackCase.cat,
          merchant_id: attackCase.merch,
          location_city: attackCase.city,
          location_lat: attackCase.lat,
          location_lng: attackCase.lng,
          device_type: attackCase.dev,
          ip_address: attackCase.ip,
          os_type: attackCase.os,
          bank_name: banks[i % banks.length],
          timestamp: new Date(d.getTime() - i * 1800000).toISOString(),
        })
      } else {
        const profile = safeProfiles[i % safeProfiles.length]
        const amt = Math.floor(profile.minAmt + Math.random() * (profile.maxAmt - profile.minAmt))
        const hour = profile.hourRange[0] + Math.floor(Math.random() * (profile.hourRange[1] - profile.hourRange[0]))
        const d = new Date()
        d.setHours(hour, Math.floor(Math.random() * 59), 0, 0)

        sample.push({
          payment_type: profile.type,
          amount: amt,
          merchant_category: profile.cat,
          merchant_id: `VERIFIED_M_${i + 10}`,
          location_city: cities[i % cities.length],
          location_lat: 19.076 + i * 0.02,
          location_lng: 72.877 + i * 0.02,
          device_type: profile.device,
          ip_address: `103.21.${i + 1}.1`,
          os_type: profile.os,
          bank_name: banks[i % banks.length],
          timestamp: new Date(d.getTime() - i * 1800000).toISOString(),
        })
      }
    }

    setError("")
    setChunkStale(false)
    setFileName(attack ? "Simulated_Attack_Stream.csv" : "Standard_Statement_Sample.csv")
    setParsedData(sample)
    setResults([])
    setSummary(null)
    setExpandedRow(null)
  }

  const runBatchScan = async () => {
    if (!parsedData || parsedData.length === 0) {
      setError("No transaction records available to scan. Please load or drop a statement.")
      return
    }
    setBatchLoading(true)
    setError("")
    try {
      const { data } = await api.post<{ summary: BatchSummary; results: PredictionResult[] }>(
        "/predict/batch",
        { transactions: parsedData },
        { timeout: 120000 }
      )
      if (data && data.summary) {
        setSummary(data.summary)
        setResults(Array.isArray(data.results) ? data.results : [])
        setExpandedRow(null)
      } else {
        setError("Invalid response format received from inference service.")
      }
    } catch (err: any) {
      setError(extractApiError(err, "Batch scan execution failed. Check system logs."))
    } finally {
      setBatchLoading(false)
    }
  }

  const handleDropzoneKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault()
      fileInputRef.current?.click()
    }
  }

  return (
    <div className="flex flex-col gap-8 max-w-[1500px] mx-auto animate-fadeIn">
      {/* ── Mode Switcher & Title ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <span className="w-1.5 h-1.5 rounded-full bg-pg-accent" />
            <span className="text-[11px] font-semibold text-pg-accent tracking-wider uppercase">
              Decision Laboratory
            </span>
            <span className="text-pg-text-muted">·</span>
            <span className="text-[11px] text-pg-text-muted font-medium">Inference Engine</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-pg-text-white">
            Scan & Simulate
          </h1>
          <p className="text-[13px] text-pg-text-muted mt-1">
            Test single transactions interactively or upload bulk banking statements for neural risk scoring.
          </p>
        </div>

        {/* Pill Switcher */}
        <div
          role="tablist"
          aria-label="Scan mode"
          className="inline-flex p-1 rounded-xl bg-pg-surface-2 border border-pg-border backdrop-blur-md"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "simulator"}
            onClick={() => setActiveTab("simulator")}
            className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-[12px] font-medium transition-all duration-150 cursor-pointer ${
              activeTab === "simulator"
                ? "bg-pg-accent-soft text-pg-text-bright border border-pg-border-active shadow-sm"
                : "text-pg-text-muted hover:text-pg-text-bright"
            }`}
          >
            <Sliders className="w-3.5 h-3.5 text-pg-accent" strokeWidth={1.75} />
            <span>Interactive Simulator</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "batch"}
            onClick={() => setActiveTab("batch")}
            className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-[12px] font-medium transition-all duration-150 cursor-pointer ${
              activeTab === "batch"
                ? "bg-pg-accent-soft text-pg-text-bright border border-pg-border-active shadow-sm"
                : "text-pg-text-muted hover:text-pg-text-bright"
            }`}
          >
            <FileSpreadsheet className="w-3.5 h-3.5 text-pg-accent" strokeWidth={1.75} />
            <span>Batch File Scanner</span>
          </button>
        </div>
      </div>

      {/* ── TAB 1: INTERACTIVE SIMULATOR ── */}
      {activeTab === "simulator" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8">
          {/* Form Side */}
          <div className="lg:col-span-7 flex flex-col gap-6">
            {/* Quick Demo Preset Chips */}
            <GlassCard className="p-4 flex flex-col gap-2">
              <span className="text-[11px] font-semibold text-pg-text-muted uppercase tracking-wider">
                Quick Scenario Presets
              </span>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                {PRESET_DEMOS.map((p) => (
                  <button
                    key={p.name}
                    type="button"
                    onClick={() => {
                      const presetData = { ...p.data }
                      setSimForm(presetData)
                      runSimulator(presetData)
                    }}
                    className="p-3 rounded-xl border border-pg-border bg-pg-surface-2/60 hover:bg-pg-surface-2 hover:border-pg-accent/40 text-left transition-all duration-150 cursor-pointer group"
                  >
                    <div className="text-[12px] font-bold text-pg-text-bright group-hover:text-pg-accent">
                      {p.name}
                    </div>
                    <div className="text-[10px] text-pg-text-muted mt-1 line-clamp-2 leading-relaxed">
                      {p.desc}
                    </div>
                  </button>
                ))}
              </div>
            </GlassCard>

            {/* Parameter Inputs */}
            <GlassCard className="flex flex-col gap-5">
              <div className="flex items-center justify-between pb-3 border-b border-pg-border/60">
                <h3 className="text-[14px] font-semibold text-pg-text-bright">
                  Transaction Parameters
                </h3>
                <span className="text-[11px] text-pg-text-muted">ISO-8583 Aligned</span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label
                    htmlFor="sim-amount"
                    className="block text-[12px] font-medium text-pg-text-bright mb-1.5"
                  >
                    Amount (₹ INR)
                  </label>
                  <input
                    id="sim-amount"
                    type="number"
                    min="1"
                    step="any"
                    value={simForm.amount}
                    onChange={(e) => {
                      const parsed = parseFloat(e.target.value)
                      setSimForm({ ...simForm, amount: Number.isFinite(parsed) ? parsed : 0 })
                    }}
                    className="w-full ios-glass-input p-3 text-pg-text-bright text-[14px] font-semibold"
                  />
                </div>

                <div>
                  <label
                    htmlFor="sim-category"
                    className="block text-[12px] font-medium text-pg-text-bright mb-1.5"
                  >
                    Merchant Category
                  </label>
                  <select
                    id="sim-category"
                    value={simForm.merchant_category}
                    onChange={(e) => setSimForm({ ...simForm, merchant_category: e.target.value })}
                    className="w-full ios-glass-input p-3 text-pg-text-bright text-[14px] cursor-pointer"
                  >
                    {CATEGORY_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="sim-payment-type"
                    className="block text-[12px] font-medium text-pg-text-bright mb-1.5"
                  >
                    Payment Method
                  </label>
                  <select
                    id="sim-payment-type"
                    value={simForm.payment_type}
                    onChange={(e) => setSimForm({ ...simForm, payment_type: e.target.value })}
                    className="w-full ios-glass-input p-3 text-pg-text-bright text-[14px] cursor-pointer"
                  >
                    <option value="p2m">P2M (Person to Merchant)</option>
                    <option value="p2p">P2P (Peer to Peer)</option>
                    <option value="ecommerce">Online / E-Commerce</option>
                    <option value="bill_payment">Bill Payment</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="sim-bank"
                    className="block text-[12px] font-medium text-pg-text-bright mb-1.5"
                  >
                    Issuing Bank
                  </label>
                  <select
                    id="sim-bank"
                    value={simForm.bank_name}
                    onChange={(e) => setSimForm({ ...simForm, bank_name: e.target.value })}
                    className="w-full ios-glass-input p-3 text-pg-text-bright text-[14px] cursor-pointer"
                  >
                    <option value="HDFC">HDFC Bank</option>
                    <option value="SBI">State Bank of India</option>
                    <option value="ICICI">ICICI Bank</option>
                    <option value="Axis">Axis Bank</option>
                    <option value="Kotak">Kotak Mahindra</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="sim-device"
                    className="block text-[12px] font-medium text-pg-text-bright mb-1.5"
                  >
                    Client Device
                  </label>
                  <select
                    id="sim-device"
                    value={simForm.device_type}
                    onChange={(e) => setSimForm({ ...simForm, device_type: e.target.value })}
                    className="w-full ios-glass-input p-3 text-pg-text-bright text-[14px] cursor-pointer"
                  >
                    <option value="android">Android (Mobile App)</option>
                    <option value="ios">iOS (Apple iPhone)</option>
                    <option value="web">Web Browser</option>
                    <option value="desktop">Desktop Emulator</option>
                  </select>
                </div>

                <div>
                  <label
                    htmlFor="sim-city"
                    className="block text-[12px] font-medium text-pg-text-bright mb-1.5"
                  >
                    Originating City
                  </label>
                  <input
                    id="sim-city"
                    type="text"
                    value={simForm.location_city}
                    onChange={(e) => setSimForm({ ...simForm, location_city: e.target.value })}
                    className="w-full ios-glass-input p-3 text-pg-text-bright text-[14px]"
                  />
                </div>
              </div>

              {simError && (
                <div
                  role="alert"
                  className="p-3 rounded-xl bg-pg-red-soft text-pg-red text-[12px] border border-pg-red/25"
                >
                  {simError}
                </div>
              )}

              <button
                type="button"
                onClick={() => runSimulator()}
                disabled={simLoading}
                className="ios-glass-button-primary w-full py-3.5 text-[14px] flex items-center justify-center gap-2 mt-2 disabled:opacity-60"
              >
                {simLoading ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>Analyzing Transaction Risk...</span>
                  </>
                ) : (
                  <>
                    <Zap className="w-4 h-4" />
                    <span>Run Real-Time Risk Analysis</span>
                  </>
                )}
              </button>
            </GlassCard>
          </div>

          {/* Results Side */}
          <div className="lg:col-span-5 flex flex-col gap-6">
            <GlassCard className="flex flex-col p-6 min-h-[480px]">
              <div className="flex items-center justify-between pb-3 border-b border-pg-border/60 mb-6">
                <div>
                  <h3 className="text-[15px] font-semibold text-pg-text-bright">
                    Risk Assessment & Decision
                  </h3>
                  <span className="text-[11px] text-pg-text-muted">Automated Fraud Screening</span>
                </div>
                {simResult && (
                  <RiskBadge
                    level={getRiskLevelLabel(
                      simResult.prediction,
                      simResult.risk_level,
                      simResult.risk_score
                    )}
                    size="lg"
                  />
                )}
              </div>

              {!simResult && !simLoading ? (
                <div className="flex-1 flex flex-col items-center justify-center text-center p-8 text-pg-text-muted">
                  <Sparkles className="w-10 h-10 text-pg-accent/60 mb-3" />
                  <h4 className="text-[14px] font-semibold text-pg-text-bright">
                    Awaiting Simulation Input
                  </h4>
                  <p className="text-[12px] mt-1 max-w-[280px]">
                    Select a preset scenario or click &ldquo;Run Real-Time Risk Analysis&rdquo; to test the evaluation.
                  </p>
                </div>
              ) : simLoading ? (
                <div className="flex-1 flex flex-col items-center justify-center text-center p-8">
                  <div className="w-12 h-12 rounded-full border-2 border-pg-accent border-t-transparent animate-spin mb-4" />
                  <p className="text-[13px] font-semibold text-pg-text-bright">
                    Evaluating Risk Factors & Deviation...
                  </p>
                </div>
              ) : simResult ? (
                <div className="flex flex-col gap-6 animate-fadeIn">
                  {/* Gauge Metric */}
                  <div className="p-5 rounded-2xl bg-gradient-to-br from-pg-surface-2 to-pg-surface-3 border border-pg-border flex items-center justify-between">
                    <div>
                      <div className="text-[11px] font-semibold text-pg-text-muted uppercase tracking-wider">
                        Risk Probability
                      </div>
                      <div
                        className={`text-4xl font-extrabold tracking-tight mt-1 ${getRiskColorClass(
                          simResult.risk_score
                        )}`}
                      >
                        {simResult.risk_score}%
                      </div>
                      <div className="text-[11px] text-pg-text-muted mt-1">
                        Assessed Risk Level:{" "}
                        <strong className="capitalize">{simResult.risk_level}</strong>
                      </div>
                    </div>

                    <div className="text-right">
                      <div className="text-[11px] font-semibold text-pg-text-muted uppercase tracking-wider">
                        Deviation Factor
                      </div>
                      <div className="text-[14px] font-bold font-mono text-pg-text-bright mt-1">
                        {typeof simResult.anomaly_score === "number"
                          ? simResult.anomaly_score.toFixed(3)
                          : "—"}
                      </div>
                      <span
                        className={`inline-block mt-1 text-[10px] font-bold px-2 py-0.5 rounded-full ${
                          simResult.is_anomaly
                            ? "bg-pg-red-soft text-pg-red"
                            : "bg-pg-green-soft text-pg-green"
                        }`}
                      >
                        {simResult.is_anomaly ? "Outlier Pattern" : "Normal Cluster"}
                      </span>
                    </div>
                  </div>

                  {/* Shared TreeSHAP Breakdown */}
                  <ShapBreakdown
                    shap={simResult.shap_explanation}
                    summary={simResult.shap_summary}
                    compact
                    maxItems={6}
                  />

                  <div className="p-3 rounded-xl bg-pg-surface-2 border border-pg-border text-[11px] text-pg-text-muted flex items-center justify-between gap-2">
                    <span>Transaction Token:</span>
                    <span className="font-mono text-pg-accent font-semibold truncate">
                      {simResult.transaction_id}
                    </span>
                  </div>
                </div>
              ) : null}
            </GlassCard>
          </div>
        </div>
      )}

      {/* ── TAB 2: BATCH FILE SCANNER ── */}
      {activeTab === "batch" && (
        <div className="flex flex-col gap-6">
          {/* Dropzone Card */}
          <GlassCard className="p-8 flex flex-col items-center justify-center text-center">
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv,.pdf"
              aria-label="Upload CSV or PDF bank statement"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) handleFile(f)
                e.target.value = ""
              }}
            />

            <div
              role="button"
              tabIndex={0}
              aria-label="Drop or browse CSV or PDF statement file"
              onKeyDown={handleDropzoneKeyDown}
              onDrop={(e) => {
                e.preventDefault()
                setDragActive(false)
                const f = e.dataTransfer.files?.[0]
                if (f) handleFile(f)
              }}
              onDragOver={(e) => {
                e.preventDefault()
                setDragActive(true)
              }}
              onDragLeave={() => setDragActive(false)}
              onClick={() => fileInputRef.current?.click()}
              className={`
                w-full max-w-[700px] border border-dashed rounded-xl p-8
                flex flex-col items-center justify-center gap-3 cursor-pointer
                transition-all duration-200 focus:outline-none focus:ring-2 focus:ring-pg-accent/50
                ${
                  dragActive
                    ? "border-pg-accent bg-pg-accent-soft"
                    : "border-pg-border-hover hover:border-pg-accent/50 bg-pg-surface-2/40"
                }
              `}
            >
              <div className="w-11 h-11 rounded-lg bg-pg-accent-soft border border-pg-accent/25 text-pg-accent flex items-center justify-center mb-1">
                <Upload className="w-5 h-5" strokeWidth={1.75} />
              </div>
              <h3 className="text-[15px] font-semibold text-pg-text-white">
                {fileName ? fileName : "Drop bank statement or transaction CSV here"}
              </h3>
              <p className="text-[12px] text-pg-text-muted max-w-[440px]">
                Accepts CSV exports and PDF statements up to 10 MB, 50 pages, and 500 transactions.
              </p>
              <span className="mt-2 ios-glass-button-primary px-3.5 py-1.5 text-[12px] flex items-center gap-1.5">
                {parsing && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                <span>{parsing ? "Parsing File..." : "Browse Document"}</span>
              </span>
            </div>

            {/* Quick Demo Batch Loaders */}
            <div className="flex flex-wrap items-center justify-center gap-2.5 mt-6">
              <span className="text-[11px] font-medium text-pg-text-muted uppercase tracking-wider">
                Or Try Sample Statements:
              </span>
              <button
                type="button"
                onClick={() => loadSampleBatch(15, false)}
                className="ios-glass-button px-3 py-1.5 text-[12px] hover:border-pg-accent/40"
              >
                Sample Bank Statement (15 txs)
              </button>
              <button
                type="button"
                onClick={() => loadSampleBatch(20, true)}
                className="ios-glass-button px-3 py-1.5 text-[12px] text-pg-red hover:border-pg-red/40"
              >
                Simulated Attack Stream (20 txs)
              </button>
            </div>

            {error && (
              <div
                role="alert"
                className="mt-4 p-3 rounded-xl bg-pg-red-soft text-pg-red text-[12px] border border-pg-red/25 max-w-[600px] text-left flex flex-col gap-2"
              >
                <span>{error}</span>
                {chunkStale && (
                  <button
                    type="button"
                    onClick={() => window.location.reload()}
                    className="self-start inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-pg-accent text-white text-[11px] font-medium cursor-pointer hover:opacity-90"
                  >
                    <RefreshCw className="w-3 h-3" />
                    <span>Reload Latest Version</span>
                  </button>
                )}
              </div>
            )}
          </GlassCard>

          {/* Action Row when data parsed */}
          {parsedData.length > 0 && (
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-2xl bg-pg-surface border border-pg-border shadow-sm">
              <div className="flex items-center gap-3">
                <FileText className="w-5 h-5 text-pg-accent shrink-0" />
                <div>
                  <div className="text-[13px] font-bold text-pg-text-bright">
                    {parsedData.length} Transactions Staged for Analysis
                  </div>
                  <div className="text-[11px] text-pg-text-muted">Source: {fileName}</div>
                </div>
              </div>

              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setParsedData([])
                    setResults([])
                    setSummary(null)
                    setExpandedRow(null)
                    setFileName("")
                  }}
                  className="ios-glass-button text-pg-text-muted px-3 py-2 text-[12px]"
                >
                  Clear
                </button>
                <button
                  type="button"
                  onClick={runBatchScan}
                  disabled={batchLoading}
                  className="ios-glass-button-primary px-5 py-2 text-[13px] flex items-center gap-2 disabled:opacity-60"
                >
                  {batchLoading ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      <span>Processing Batch Pipeline...</span>
                    </>
                  ) : (
                    <>
                      <Zap className="w-4 h-4" />
                      <span>Execute Batch Inference</span>
                    </>
                  )}
                </button>
              </div>
            </div>
          )}

          {/* Summary Cards (includes Flagged / Review) */}
          {summary && (
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4 animate-fadeIn">
              <GlassCard className="p-4">
                <span className="text-[11px] text-pg-text-muted uppercase font-semibold">
                  Analyzed
                </span>
                <div className="text-2xl font-bold text-pg-text-white mt-1">
                  {summary.total_analyzed}
                </div>
              </GlassCard>
              <GlassCard className="p-4">
                <span className="text-[11px] text-pg-green uppercase font-semibold">Approved</span>
                <div className="text-2xl font-bold text-pg-green mt-1">
                  {summary.total_approved}
                </div>
              </GlassCard>
              <GlassCard className="p-4">
                <span className="text-[11px] text-pg-amber uppercase font-semibold">
                  Review (Flagged)
                </span>
                <div className="text-2xl font-bold text-pg-amber mt-1">
                  {summary.total_flagged ?? 0}
                </div>
              </GlassCard>
              <GlassCard className="p-4">
                <span className="text-[11px] text-pg-red uppercase font-semibold">
                  Threats Blocked
                </span>
                <div className="text-2xl font-bold text-pg-red mt-1">{summary.total_blocked}</div>
              </GlassCard>
              <GlassCard className="p-4">
                <span className="text-[11px] text-pg-accent uppercase font-semibold">
                  Mean Risk Score
                </span>
                <div className="text-2xl font-bold text-pg-accent mt-1">
                  {summary.avg_risk_score}%
                </div>
              </GlassCard>
            </div>
          )}

          {/* Results Table */}
          {results.length > 0 && (
            <GlassCard className="p-0 overflow-hidden flex flex-col">
              <div className="p-4 border-b border-pg-border flex items-center justify-between">
                <h3 className="text-[14px] font-semibold text-pg-text-bright">Inference Results</h3>
                <span className="text-[11px] text-pg-text-muted">
                  {results.length} rows evaluated
                </span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left">
                  <thead>
                    <tr className="border-b border-pg-border bg-pg-surface-2/60 text-[11px] font-semibold text-pg-text-muted uppercase tracking-wider">
                      <th className="py-3 px-4">TX ID</th>
                      <th className="py-3 px-4 text-center">Risk Score</th>
                      <th className="py-3 px-4 text-center">Anomaly Flag</th>
                      <th className="py-3 px-4 text-center">Decision</th>
                      <th className="py-3 px-4 text-right">Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {results.map((r) => {
                      const rowKey = r.transaction_id
                      const isExpanded = expandedRow === rowKey
                      const toggleRow = () =>
                        setExpandedRow((prev) => (prev === rowKey ? null : rowKey))
                      const onRowKeyDown = (e: KeyboardEvent<HTMLTableRowElement>) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault()
                          toggleRow()
                        }
                      }
                      const badgeLevel = getRiskLevelLabel(
                        r.prediction,
                        r.risk_level,
                        r.risk_score
                      )

                      return (
                        <Fragment key={rowKey}>
                          <tr
                            role="button"
                            tabIndex={0}
                            aria-expanded={isExpanded}
                            onClick={toggleRow}
                            onKeyDown={onRowKeyDown}
                            className="border-b border-pg-border/40 text-[12px] hover:bg-pg-surface-2/50 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-pg-accent/40 transition-colors cursor-pointer"
                          >
                            <td className="py-3 px-4 font-mono text-pg-accent font-semibold">
                              {r.transaction_id}
                            </td>
                            <td className="py-3 px-4 text-center">
                              <span
                                className={`font-mono font-bold ${getRiskColorClass(
                                  r.risk_score
                                )}`}
                              >
                                {r.risk_score}%
                              </span>
                            </td>
                            <td className="py-3 px-4 text-center">
                              <span
                                className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                                  r.is_anomaly
                                    ? "bg-pg-red-soft text-pg-red border border-pg-red/20"
                                    : "bg-pg-green-soft text-pg-green border border-pg-green/20"
                                }`}
                              >
                                {r.is_anomaly ? "Outlier" : "Normal"}
                              </span>
                            </td>
                            <td className="py-3 px-4 text-center">
                              <RiskBadge level={badgeLevel} size="sm" />
                            </td>
                            <td className="py-3 px-4 text-right">
                              <button
                                type="button"
                                aria-label={
                                  isExpanded
                                    ? `Collapse explanation for ${r.transaction_id}`
                                    : `Expand explanation for ${r.transaction_id}`
                                }
                                aria-expanded={isExpanded}
                                onClick={(e) => {
                                  e.stopPropagation()
                                  toggleRow()
                                }}
                                className="p-1 rounded text-pg-text-muted hover:text-pg-text-bright cursor-pointer"
                              >
                                {isExpanded ? (
                                  <ChevronUp className="w-4 h-4" />
                                ) : (
                                  <ChevronDown className="w-4 h-4" />
                                )}
                              </button>
                            </td>
                          </tr>

                          {isExpanded && (
                            <tr className="bg-pg-surface-2/30 border-b border-pg-border/50">
                              <td colSpan={5} className="p-4">
                                <div className="rounded-xl border border-pg-border p-4 bg-pg-surface/90">
                                  <ShapBreakdown
                                    shap={r.shap_explanation}
                                    summary={r.shap_summary}
                                    title={`Risk Factor Breakdown — ${r.transaction_id}`}
                                  />
                                </div>
                              </td>
                            </tr>
                          )}
                        </Fragment>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </GlassCard>
          )}
        </div>
      )}
    </div>
  )
}
