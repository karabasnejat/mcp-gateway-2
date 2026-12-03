import { useEffect, useState } from "react"
import { Download, Play, RefreshCw, ScanSearch } from "lucide-react"
import { api, type Candidate, type DiscoveryRun, type Heartbeat } from "@/api"
import { useStore } from "@/store"
import { Badge, Empty, JsonEditor, ago, fmtTime, pretty } from "@/ui"

const SAMPLE = {
  openapi: "3.0.0",
  info: { title: "customer-management (yeni operasyonlar)", version: "1.1.0" },
  paths: {
    "/customers/{customer_id}/cards": {
      get: {
        operationId: "list_customer_cards", summary: "List customer cards",
        description: "Returns credit and debit cards of a customer with masked numbers and limits.",
        parameters: [{ name: "customer_id", in: "path", required: true, schema: { type: "string" } }],
      },
    },
    "/branches": {
      get: {
        operationId: "list_branches", summary: "List branches",
        parameters: [{ name: "city", in: "query", schema: { type: "string" }, description: "Filter by city" }],
      },
    },
  },
}

const EVENT_CLS: Record<string, string> = {
  ActivityTaskCompleted: "ok", WorkflowExecutionCompleted: "ok", ActivityTaskFailed: "err", WorkflowExecutionFailed: "err",
  WorkflowExecutionSignaled: "info", WorkflowExecutionStarted: "info",
}

export function AutoDiscovery() {
  const { me, servers, canManage, run } = useStore()
  const [runs, setRuns] = useState<DiscoveryRun[]>([])
  const [requested, setRequested] = useState(false)
  const [hbs, setHbs] = useState<Heartbeat[]>([])
  const [sel, setSel] = useState<number | null>(null)
  const [spec, setSpec] = useState(pretty(SAMPLE))
  const [target, setTarget] = useState("customer-management")
  const [cands, setCands] = useState<Candidate[]>([])

  const load = async () => {
    const [r, h] = await Promise.all([api.runs(), api.heartbeats()])
    setRuns(r.runs); setRequested(r.scan_requested); setHbs(h)
  }
  useEffect(() => {
    load()
    const id = setInterval(load, 3000)
    return () => clearInterval(id)
  }, [])
  const current = runs.find((r) => r.id === sel) ?? runs[0]
  const httpServers = servers.filter((s) => s.kind === "http" && canManage(s.owner_team))

  return (
    <div className="stack">
      <div className="split wide-left">
        <div className="card">
          <div className="card-head">
            <div>
              <h2>AutoCrawlerWorkflow</h2>
              <p>Cadence cron workflow · task list <span className="mono">mcp-discovery</span> · "Scan now" bir workflow sinyalidir</p>
            </div>
            <button className="primary" disabled={!me || requested} onClick={() => run(() => api.scan(), "Scan now sinyali gönderildi").then(load)}>
              {requested ? <RefreshCw /> : <Play />}{requested ? "Sinyal kuyrukta" : "Şimdi tara"}
            </button>
          </div>
          <div className="table-wrap">
            <table className="grid">
              <thead><tr><th>Run</th><th>Tetikleyici</th><th>Durum</th><th>Başlangıç</th><th className="num">Yeni</th><th className="num">Olay</th></tr></thead>
              <tbody>
                {runs.map((r) => {
                  const fresh = Object.values(r.results).reduce((a, x) => a + (Number((x as any).new) || 0), 0)
                  return (
                    <tr key={r.id} className={`clickable ${current?.id === r.id ? "selected" : ""}`} onClick={() => setSel(r.id)}>
                      <td className="mono">{r.run_id}</td>
                      <td><Badge kind={r.trigger === "signal" ? "info" : "muted"}>{r.trigger}</Badge></td>
                      <td><Badge kind={r.status === "completed" ? "ok" : "brand"}>{r.status}</Badge></td>
                      <td className="muted">{ago(r.started_at)}</td>
                      <td className="num">{fresh}</td>
                      <td className="num">{r.history.length}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {!runs.length && <div style={{ padding: 16 }}><Empty title="Henüz çalıştırma yok" /></div>}
          </div>
        </div>
        <div className="card">
          <div className="card-head"><div><h2>Olay geçmişi</h2><p>{current ? `${current.workflow_id} / ${current.run_id}` : "—"}</p></div></div>
          <ul className="timeline" style={{ maxHeight: 420, overflow: "auto" }}>
            {(current?.history ?? []).map((e) => (
              <li key={e.id} className={EVENT_CLS[e.type] ?? ""}>
                <span className="t-type">{e.type}</span>{e.activity && <> · <b>{e.activity}</b></>}
                <div className="t-meta">
                  {fmtTime(e.ts)}
                  {e.attempt ? ` · deneme ${e.attempt}` : ""}
                  {e.duration_ms !== undefined ? ` · ${e.duration_ms} ms` : ""}
                  {e.marker ? ` · ${e.marker}` : ""}
                  {e.signal ? ` · sinyal: ${e.signal}` : ""}
                  {e.reason ? ` · ${e.reason}` : ""}
                </div>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div><h2>MCPFx heartbeat metriği</h2><p>Native sunucular kendini kaydettirmez; AutoCrawler bu metriği görünce listTools ile araçlarını çeker.</p></div>
        </div>
        <div className="table-wrap">
          <table className="grid">
            <thead><tr><th>Sunucu</th><th>Sahip</th><th>Çerçeve</th><th>Tier</th><th>URL</th><th>Son sinyal</th></tr></thead>
            <tbody>
              {hbs.map((h) => (
                <tr key={h.name}>
                  <td className="mono">{h.name}</td><td>{h.owner_team}</td><td><span className="tag">{h.framework || "—"}</span></td>
                  <td>{h.tier}</td><td className="mono muted">{h.url}</td>
                  <td>{h.age_seconds < 30 ? <Badge kind="ok">{h.age_seconds} sn</Badge> : <Badge kind="brand">{h.age_seconds} sn (bayat)</Badge>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div><h2>OpenAPI belgesinden aday araçlar</h2><p>Belgeyi yapıştır, tara, adayları taslak olarak içe aktar. Hiçbiri otomatik yayınlanmaz.</p></div>
          <div className="btn-row">
            <select className="select input" style={{ width: 240 }} value={target} onChange={(e) => setTarget(e.target.value)}>
              {httpServers.length ? httpServers.map((s) => <option key={s.name}>{s.name}</option>) : <option value="">Yönetebildiğin REST sunucusu yok</option>}
            </select>
            <button className="primary" disabled={!me} onClick={async () => {
              let parsed
              try { parsed = JSON.parse(spec) } catch { return }
              const r = await run(() => api.openapiPreview(parsed))
              if (r) setCands(r.candidates)
            }}><ScanSearch />Tara</button>
          </div>
        </div>
        <div className="split">
          <JsonEditor value={spec} onChange={setSpec} />
          <div className="table-wrap" style={{ alignSelf: "start" }}>
            <table className="grid">
              <thead><tr><th>Aday</th><th>Method</th><th>Path</th><th /></tr></thead>
              <tbody>
                {cands.map((c) => (
                  <tr key={c.name}>
                    <td><span className="mono">{c.name}</span><div className="muted" style={{ fontSize: 11 }}>{c.description}</div></td>
                    <td><span className="tag">{c.method}</span></td>
                    <td className="mono">{c.path}</td>
                    <td><button className="outline small" disabled={!target} onClick={() => run(() => api.buildTool(target, {
                      name: c.name, description: c.description, method: c.method, path: c.path, input_schema: c.input_schema,
                      query_params: c.binding.query_params ?? [], body_params: c.binding.body_params ?? null,
                    }), `${c.name} taslak olarak eklendi (kapalı)`)}><Download />İçe aktar</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!cands.length && <div style={{ padding: 16 }}><Empty title="Aday yok" text="Önce belgeyi tara." /></div>}
          </div>
        </div>
      </div>
    </div>
  )
}
