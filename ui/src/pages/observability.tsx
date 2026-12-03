import { useEffect, useMemo, useState } from "react"
import { api, type CallRecord, type Mesh } from "@/api"
import { Badge, Empty, Fact, KIND, fmtTime } from "@/ui"

const OUT: Record<string, string> = { ok: "ok", error: "warn", denied: "brand", rate_limited: "brand" }

function pct(xs: number[], p: number) {
  if (!xs.length) return 0
  const s = [...xs].sort((a, b) => a - b)
  return s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))]
}

export function Observability() {
  const [calls, setCalls] = useState<CallRecord[]>([])
  const [mesh, setMesh] = useState<Mesh | null>(null)
  const [filter, setFilter] = useState("all")
  useEffect(() => {
    const load = () => api.observability().then((o) => { setCalls(o.calls); setMesh(o.muttley) }).catch(() => {})
    load()
    const id = setInterval(load, 3000)
    return () => clearInterval(id)
  }, [])
  const lat = calls.map((c) => c.latency_ms)
  const redactions = calls.reduce((n, c) => n + Object.values(c.redactions ?? {}).reduce((a, b) => a + b, 0), 0)
  const byTool = useMemo(() => {
    const m = new Map<string, { n: number; err: number; lat: number[]; kind: string }>()
    for (const c of calls) {
      const k = `${c.server}.${c.tool}`
      const v = m.get(k) ?? { n: 0, err: 0, lat: [], kind: c.kind }
      v.n++; if (c.outcome !== "ok") v.err++; v.lat.push(c.latency_ms)
      m.set(k, v)
    }
    return [...m.entries()].sort((a, b) => b[1].n - a[1].n)
  }, [calls])
  const shown = calls.filter((c) => filter === "all" || c.outcome === filter)
  const maxN = Math.max(1, ...byTool.map(([, v]) => v.n))

  return (
    <div className="stack">
      <div className="facts">
        <Fact label="İstek" value={calls.length} sub="son 500 çağrı" />
        <Fact label="Reddedilen" value={calls.filter((c) => c.outcome === "denied").length} sub="policy / grant" accent />
        <Fact label="Rate limit" value={calls.filter((c) => c.outcome === "rate_limited").length} />
        <Fact label="Hata" value={calls.filter((c) => c.outcome === "error").length} sub="upstream isError" />
        <Fact label="p50 / p95" value={`${pct(lat, 50)} / ${pct(lat, 95)}`} sub="ms, uçtan uca" />
        <Fact label="Maskelenen" value={redactions} sub="PII değeri" />
      </div>

      <div className="split">
        <div className="card">
          <div className="card-head"><div><h2>Araç bazında trafik</h2><p>Prometheus: mcpgw_tool_calls_total, mcpgw_tool_call_duration_seconds</p></div></div>
          <div className="table-wrap">
            <table className="grid">
              <thead><tr><th>Araç</th><th>Çağrı</th><th className="num">Red/hata</th><th className="num">p95 ms</th></tr></thead>
              <tbody>
                {byTool.map(([k, v]) => (
                  <tr key={k}>
                    <td><span className="mono">{k}</span><div className="muted" style={{ fontSize: 11 }}>{KIND[v.kind as keyof typeof KIND]?.label}</div></td>
                    <td style={{ minWidth: 140 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <div style={{ height: 8, borderRadius: 4, background: "var(--brand)", width: `${(v.n / maxN) * 100}%`, minWidth: 4 }} />{v.n}
                      </div>
                    </td>
                    <td className="num">{v.err}</td>
                    <td className="num">{pct(v.lat, 95)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!byTool.length && <div style={{ padding: 16 }}><Empty title="Henüz çağrı yok" text="Playground'dan ya da e2e testinden çağrı yap." /></div>}
          </div>
        </div>
        <div className="card">
          <div className="card-head"><div><h2>Muttley (service mesh)</h2><p>IDL-backed çağrılar servis adıyla yönlendirilir</p></div></div>
          <div className="table-wrap">
            <table className="grid">
              <thead><tr><th>Servis</th><th>Protokol</th><th>Hedef</th><th className="num">İstek</th></tr></thead>
              <tbody>
                {(mesh?.routes ?? []).map((r) => (
                  <tr key={r.service}>
                    <td className="mono">{r.service}</td><td><span className="tag">{r.protocol}</span></td>
                    <td className="mono muted">{r.upstream}</td>
                    <td className="num">{mesh?.requests.find((x) => x.service === r.service)?.count ?? 0}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {mesh && <p className="hint" style={{ marginTop: 8 }}>Dinleyiciler: HTTP :{mesh.listeners.http} · gRPC :{mesh.listeners.grpc} · TChannel :{mesh.listeners.tchannel}</p>}
          {!mesh && <p className="form-error">Muttley'e ulaşılamıyor.</p>}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div><h2>Son çağrılar</h2><p>Audit kaydı: kimlik, uygulama, karar, sonuç, gecikme, trace</p></div>
          <div className="subtabs" style={{ margin: 0 }}>
            {["all", "ok", "denied", "error", "rate_limited"].map((f) => (
              <button key={f} className={`chip-btn ${filter === f ? "active" : ""}`} onClick={() => setFilter(f)}>{f === "all" ? "Tümü" : f}</button>
            ))}
          </div>
        </div>
        <div className="table-wrap" style={{ maxHeight: 520, overflow: "auto" }}>
          <table className="grid">
            <thead><tr><th>Zaman</th><th>Çağıran</th><th>Araç</th><th>Sonuç</th><th>Karar</th><th className="num">ms</th><th>PII</th><th>Trace</th></tr></thead>
            <tbody>
              {shown.slice(0, 200).map((c) => (
                <tr key={c.request_id}>
                  <td className="muted" style={{ whiteSpace: "nowrap" }}>{fmtTime(c.ts)}</td>
                  <td><span className="mono">{c.caller}</span>{c.app && <div className="muted" style={{ fontSize: 11 }}>app {c.app}</div>}</td>
                  <td className="mono">{c.server}.{c.tool}</td>
                  <td><Badge kind={OUT[c.outcome]}>{c.outcome}</Badge></td>
                  <td className="muted" style={{ fontSize: 11, maxWidth: 320 }}>{c.decision}</td>
                  <td className="num">{c.latency_ms}</td>
                  <td>{Object.entries(c.redactions ?? {}).map(([k, n]) => <span key={k} className="tag" style={{ marginRight: 4 }}>{k}×{n}</span>)}</td>
                  <td className="mono muted" style={{ fontSize: 11 }}>{c.trace_id?.slice(0, 10)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
