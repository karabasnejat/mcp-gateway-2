// Akbank CodeWiki tasarım dilindeki paylaşılan bileşenler.
import { useEffect, useRef, useState, type ReactNode } from "react"
import {
  Boxes, Check, CircleAlert, CircleCheck, CircleDashed, Clock, Copy, Globe, Network, Radio, Search, Server,
  ShieldCheck, UserRound, X, type LucideIcon,
} from "lucide-react"
import type { DiffEntry, Kind, ToolStatus } from "@/api"
import { useStore } from "@/store"

// ---------- hash router ----------
export function useRoute(): string {
  const [route, setRoute] = useState(() => location.hash.slice(1) || "/")
  useEffect(() => {
    const on = () => {
      setRoute(location.hash.slice(1) || "/")
      window.scrollTo({ top: 0 })
    }
    window.addEventListener("hashchange", on)
    return () => window.removeEventListener("hashchange", on)
  }, [])
  return route
}
export const go = (path: string) => {
  location.hash = path
}
export const queryParam = (key: string): string =>
  new URLSearchParams(location.hash.split("?")[1] ?? "").get(key) ?? ""

// ---------- etiketler ----------
export const KIND: Record<Kind, { label: string; icon: LucideIcon; wire: string }> = {
  http: { label: "REST", icon: Globe, wire: "HTTP/JSON · Muttley" },
  grpc: { label: "gRPC", icon: Network, wire: "Protobuf · Muttley" },
  tchannel: { label: "Thrift · TChannel", icon: Boxes, wire: "Thrift binary · Muttley" },
  native: { label: "Native MCP", icon: Radio, wire: "MCPFx · MCP proxy" },
  thirdparty: { label: "3P MCP", icon: Server, wire: "RFC 8693 · MCP proxy" },
}
export const ROLE_LABEL: Record<string, string> = {
  admin: "Platform yöneticisi", owner: "Sahip (checker)", developer: "Geliştirici (maker)", agent: "Uygulama agent'ı",
  viewer: "Görüntüleyici", user: "Kullanıcı", app_owner: "Uygulama sahibi",
}
const STATUS: Record<ToolStatus, { label: string; cls: string; icon: LucideIcon }> = {
  published: { label: "Yayında", cls: "ok", icon: CircleCheck },
  draft: { label: "Taslak", cls: "warn", icon: CircleDashed },
  pending: { label: "Onay bekliyor", cls: "info", icon: Clock },
  disabled: { label: "Kapalı", cls: "muted", icon: X },
}

export function StatusBadge({ status }: { status: ToolStatus }) {
  const s = STATUS[status]
  return <span className={`badge ${s.cls}`}><s.icon />{s.label}</span>
}

export function Badge({ kind = "muted", children, icon: Icon }: { kind?: string; children: ReactNode; icon?: LucideIcon }) {
  return <span className={`badge ${kind}`}>{Icon && <Icon />}{children}</span>
}

const TEAM_COLOR: Record<string, string> = {
  "ai-platform": "c2", "customer-team": "c1", "credit-team": "c3", "knowledge-team": "c4", "cards-team": "c6",
  "treasury-team": "c5", "genai-studio-team": "c7",
}
export const teamColor = (team: string) => TEAM_COLOR[team] ?? "c2"
export function Avatar({ name, team, size }: { name: string; team: string; size?: number }) {
  return (
    <span className={`avatar ${teamColor(team)}`} style={size ? { width: size, height: size, fontSize: size / 3 } : undefined}>
      {initials(name)}
    </span>
  )
}

export const initials = (s: string) => s.split(/[.\s-]/).filter(Boolean).slice(0, 2).map((x) => x[0]?.toUpperCase()).join("")

// ---------- zaman ----------
export function fmtTime(v: string | number | null | undefined): string {
  if (v === null || v === undefined) return "—"
  const d = typeof v === "number" ? new Date(v * 1000) : new Date(v.endsWith("Z") || v.includes("+") ? v : v + "Z")
  return d.toLocaleString("tr-TR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit" })
}
export function ago(v: string | number | null | undefined): string {
  if (v === null || v === undefined) return "—"
  const d = typeof v === "number" ? v * 1000 : new Date(v.endsWith("Z") || v.includes("+") ? v : v + "Z").getTime()
  const s = Math.max(0, Math.round((Date.now() - d) / 1000))
  if (s < 60) return `${s} sn önce`
  if (s < 3600) return `${Math.round(s / 60)} dk önce`
  return `${Math.round(s / 3600)} sa önce`
}

// ---------- yapı taşları ----------
export function PageHead({ title, desc, eyebrow }: { title: string; desc: string; eyebrow?: string }) {
  const { me } = useStore()
  const team = me ? me.teams.find((t) => me.team_names[t]) ?? me.teams[0] ?? (me.is_admin ? "ai-platform" : "") : ""
  return (
    <div className="wrap page-head">
      <div>
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h1>{title}</h1>
        <p>{desc}</p>
      </div>
      <div className="access-card">
        {me ? <Avatar name={me.name} team={team} size={40} /> : <span className="ac-icon">{<UserRound />}</span>}
        <div>
          <small>{me ? `${(ROLE_LABEL[me.role] ?? me.role).toUpperCase()} · ${me.team_names[team] ?? team}` : "OTURUM YOK"}</small>
          <strong>{me ? me.name : "Salt okunur görünüm"}</strong>
        </div>
        <button className="outline small" onClick={() => go("/login")}>{me ? "Kullanıcı değiştir" : "Giriş yap"}</button>
      </div>
    </div>
  )
}

export type TabItem = { path: string; label: string; icon?: LucideIcon; count?: number }
export function SectionTabs({ items, active, tools }: { items: TabItem[]; active: string; tools?: ReactNode }) {
  return (
    <div className="filter-row">
      <div className="tabs" role="tablist">
        {items.map((t) => (
          <button key={t.path} role="tab" aria-selected={t.path === active} className={`tab ${t.path === active ? "active" : ""}`}
            onClick={() => go(t.path)}>
            {t.icon && <t.icon />}{t.label}{t.count !== undefined && <span className="tab-count">{t.count}</span>}
          </button>
        ))}
      </div>
      {tools && <div className="filter-tools">{tools}</div>}
    </div>
  )
}

export function MiniSearch({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder: string }) {
  return (
    <label className="mini-search">
      <Search /><span className="sr-only">{placeholder}</span>
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} />
    </label>
  )
}

export function Fact({ label, value, sub, accent }: { label: string; value: ReactNode; sub?: ReactNode; accent?: boolean }) {
  return (
    <div className={`fact ${accent ? "accent" : ""}`}>
      <small>{label}</small>
      <strong>{value}</strong>
      {sub && <span>{sub}</span>}
    </div>
  )
}

export function Empty({ title, text, icon: Icon = CircleAlert }: { title: string; text?: string; icon?: LucideIcon }) {
  return <div className="empty"><Icon /><h3>{title}</h3>{text && <p>{text}</p>}</div>
}

export function Dialog({ open, onClose, title, subtitle, wide, children }: {
  open: boolean; onClose: () => void; title: string; subtitle?: string; wide?: boolean; children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])
  return (
    <dialog ref={ref} className={wide ? "wide" : ""} onClose={onClose} onCancel={onClose}>
      {open && (
        <>
          <div className="dialog-head">
            <div><h2>{title}</h2>{subtitle && <small>{subtitle}</small>}</div>
            <button className="icon-button" onClick={onClose} aria-label="Kapat"><X /></button>
          </div>
          <div className="dialog-body">{children}</div>
        </>
      )}
    </dialog>
  )
}

export function CodeBlock({ title, code, lang = "json" }: { title?: string; code: string; lang?: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="code-block">
      <div className="code-head">
        <span>{title ?? lang}</span>
        <button onClick={() => { navigator.clipboard?.writeText(code); setCopied(true); setTimeout(() => setCopied(false), 1500) }}>
          {copied ? <Check /> : <Copy />}{copied ? "Kopyalandı" : "Kopyala"}
        </button>
      </div>
      <pre>{code}</pre>
    </div>
  )
}

export const pretty = (v: unknown) => (v === undefined ? "" : typeof v === "string" ? v : JSON.stringify(v, null, 2))

const OP: Record<string, { label: string; cls: string }> = {
  server_added: { label: "sunucu eklendi", cls: "ok" }, server_removed: { label: "sunucu kaldırıldı", cls: "brand" },
  server_changed: { label: "sunucu değişti", cls: "warn" }, tool_added: { label: "araç eklendi", cls: "ok" },
  tool_removed: { label: "araç kaldırıldı", cls: "brand" }, tool_changed: { label: "araç değişti", cls: "warn" },
}

export function DiffView({ diff, limit = 50 }: { diff: DiffEntry[]; limit?: number }) {
  if (!diff.length) return <Empty title="Fark yok" text="Çalışma kopyası canlı release ile aynı." icon={ShieldCheck} />
  return (
    <div className="diff">
      {diff.slice(0, limit).map((d, i) => {
        const op = OP[d.op] ?? { label: d.op, cls: "muted" }
        const both = d.before !== undefined && d.after !== undefined
        return (
          <div className="diff-item" key={i}>
            <div className="diff-head">
              <span className={`badge ${op.cls}`}>{op.label}</span>
              <code>{d.server}{d.tool ? `.${d.tool}` : ""}{d.field ? ` · ${d.field}` : ""}</code>
            </div>
            <div className={`diff-body ${both ? "" : "one"}`}>
              {d.before !== undefined && <pre className="del">{"- " + pretty(d.before).split("\n").join("\n- ")}</pre>}
              {d.after !== undefined && <pre className="ins">{"+ " + pretty(d.after).split("\n").join("\n+ ")}</pre>}
            </div>
          </div>
        )
      })}
      {diff.length > limit && <p className="muted">… ve {diff.length - limit} değişiklik daha</p>}
    </div>
  )
}

export function JsonEditor({ value, onChange, rows }: { value: string; onChange: (v: string) => void; rows?: number }) {
  const invalid = (() => {
    try { JSON.parse(value); return false } catch { return true }
  })()
  return (
    <div>
      <textarea className="json-editor" spellCheck={false} value={value} rows={rows} onChange={(e) => onChange(e.target.value)} />
      {invalid && <p className="form-error">Geçersiz JSON</p>}
    </div>
  )
}

export function Toast() {
  const { toastMsg, dismissToast } = useStore()
  if (!toastMsg) return null
  return (
    <div className={`toast ${toastMsg.kind === "error" ? "error" : ""}`} role="status">
      <span>{toastMsg.text}</span>
      <button onClick={dismissToast}>Kapat</button>
    </div>
  )
}

export function Logo({ small }: { small?: boolean }) {
  const [failed, setFailed] = useState(false)
  if (failed) return <span className="logo-fallback" style={small ? { fontSize: 18 } : undefined}>akbank</span>
  return (
    <img className="akbank-logo" src="https://www.akbank.com/SiteAssets/img/logo.svg" alt="Akbank"
      width={small ? 104 : 132} height={small ? 26 : 32} onError={() => setFailed(true)} />
  )
}
