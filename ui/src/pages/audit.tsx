import { useEffect, useState } from "react"
import { CircleCheck } from "lucide-react"
import { api, type AuditEvent, type CallRecord } from "@/api"
import { Badge, MiniSearch, fmtTime } from "@/ui"

const CONTROLS: [string, string, string][] = [
  ["Kimlik doğrulama", "RS256 JWT (mock IdP, JWKS önbellekli); token yoksa 401", "Uygulanıyor"],
  ["ABAC (charter policy)", "Sunucu + araç seviyesi kurallar; aktör tipi, grup, on-behalf-of, uygulama", "Uygulanıyor"],
  ["Uygulama x araç grant'i", "Varsayılan ret; her çağrıda canlı kontrol, registry yoksa ret (fail-closed)", "Uygulanıyor"],
  ["Maker / checker", "Talep eden onaylayamaz; platform yöneticisi sahip onayını atlayamaz; stale talep reddedilir", "Uygulanıyor"],
  ["Şema doğrulama", "Zorunlu alanlar; gRPC/Thrift tiplerine kodlarken tip ve enum doğrulaması", "Uygulanıyor"],
  ["DLP / PII maskeleme", "Alan adı + desen: TCKN (checksum), IBAN, kart (Luhn), telefon, e-posta", "Uygulanıyor"],
  ["Rate limit", "Çağıran + sunucu (ya da araç) başına token bucket", "Uygulanıyor"],
  ["3P kimlik takası", "RFC 8693; iç token dışarı çıkmaz, act zinciri korunur", "Uygulanıyor"],
  ["Acil kapatma", "Sahip ya da yönetici sunucuyu canlıdan hemen çıkarır; kayda geçer", "Uygulanıyor"],
  ["Ağ izolasyonu / secret yönetimi", "Mesh politikası ve Vault bu POC'ta yok (Muttley yalnızca yönlendirir)", "Kapsam dışı"],
]
const ACTION_KIND = (a: string) =>
  a.includes("EMERGENCY") || a.includes("REVOKE") || a.includes("REJECT") ? "brand"
    : a.includes("PUBLISHED") || a === "GRANT" ? "ok" : a.includes("REQUEST") ? "info" : "muted"

export function AuditSecurity() {
  const [events, setEvents] = useState<AuditEvent[]>([])
  const [calls, setCalls] = useState<CallRecord[]>([])
  const [q, setQ] = useState("")
  useEffect(() => {
    const load = () => {
      api.audit().then(setEvents).catch(() => {})
      api.observability().then((o) => setCalls(o.calls)).catch(() => {})
    }
    load()
    const id = setInterval(load, 4000)
    return () => clearInterval(id)
  }, [])
  const shown = events.filter((e) => `${e.actor} ${e.action} ${e.target}`.toLowerCase().includes(q.toLowerCase()))
  const denied = calls.filter((c) => c.outcome === "denied" || c.outcome === "rate_limited")

  return (
    <div className="stack">
      <div className="card">
        <div className="card-head"><div><h2>Güvenlik kontrolleri</h2><p>Her araç çağrısı bu katmanlardan aynı sırayla geçer (Omni MCP ve aifx dahil).</p></div></div>
        <div className="table-wrap">
          <table className="grid">
            <thead><tr><th>Kontrol</th><th>Davranış</th><th>Durum</th></tr></thead>
            <tbody>
              {CONTROLS.map(([k, v, s]) => (
                <tr key={k}><td style={{ fontWeight: 600 }}>{k}</td><td className="muted">{v}</td>
                  <td>{s === "Uygulanıyor" ? <Badge kind="ok" icon={CircleCheck}>{s}</Badge> : <Badge kind="warn">{s}</Badge>}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="split wide-left">
        <div className="card">
          <div className="card-head">
            <div><h2>Kontrol düzlemi denetim kaydı</h2><p>Registry'deki her yazma işlemi: kim, ne, neye</p></div>
            <MiniSearch value={q} onChange={setQ} placeholder="Aktör, işlem, hedef" />
          </div>
          <div className="table-wrap" style={{ maxHeight: 560, overflow: "auto" }}>
            <table className="grid">
              <thead><tr><th>Zaman</th><th>Aktör</th><th>İşlem</th><th>Hedef</th></tr></thead>
              <tbody>
                {shown.map((e) => (
                  <tr key={e.id}>
                    <td className="muted" style={{ whiteSpace: "nowrap" }}>{fmtTime(e.ts)}</td>
                    <td className="mono">{e.actor}</td>
                    <td><Badge kind={ACTION_KIND(e.action)}>{e.action}</Badge></td>
                    <td className="mono" style={{ fontSize: 12 }}>{e.target}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        <div className="card">
          <div className="card-head"><div><h2>Reddedilen çağrılar</h2><p>Veri düzlemi: policy, grant ya da rate limit</p></div></div>
          <div className="stack" style={{ gap: 8, maxHeight: 560, overflow: "auto" }}>
            {denied.slice(0, 40).map((c) => (
              <div key={c.request_id} className="trace-step err" style={{ gridTemplateColumns: "1fr auto" }}>
                <div>
                  <div className="mono" style={{ fontWeight: 600 }}>{c.server}.{c.tool}</div>
                  <small>{c.caller}{c.app ? ` · app ${c.app}` : ""} · {c.decision}</small>
                </div>
                <Badge kind="brand">{c.outcome}</Badge>
              </div>
            ))}
            {!denied.length && <p className="muted">Reddedilen çağrı yok.</p>}
          </div>
        </div>
      </div>
    </div>
  )
}
