import { useEffect, useMemo, useState } from "react"
import { Send } from "lucide-react"
import { api, rpcMsg, type RpcResult } from "@/api"
import { useStore } from "@/store"
import { Badge, CodeBlock, Empty, Fact, JsonEditor, KIND, pretty } from "@/ui"

type Step = { title: string; detail: string; state: "ok" | "err" | "skip"; ms?: number }

function exampleArgs(schema: Record<string, any> | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  const examples: Record<string, unknown> = {
    customer_id: "C001", customerId: "C001", doc_id: "DOC-103", query: "kredi kartı limit", user_id: "u-1001",
    trip_id: "t-42", rider_id: "u-1001", service: "users", entry_id: "l-3", key: "OPS-1", project: "ops", summary: "Demo",
  }
  for (const k of schema?.required ?? []) out[k] = examples[k] ?? (schema?.properties?.[k]?.type === "integer" ? 1 : "")
  return out
}

export function buildTrace(res: RpcResult, method: string, kind?: string): Step[] {
  const a = res.audit
  const steps: Step[] = []
  steps.push(res.http_status === 401 ? { title: "Kimlik doğrulama", detail: "Token geçersiz → 401", state: "err" }
    : { title: "Kimlik doğrulama", detail: a ? `${a.caller} (${a.actor_type}${a.app ? `, app ${a.app}` : ""}${a.obo ? `, adına: ${a.obo}` : ""})` : "JWT doğrulandı", state: "ok" })
  if (res.http_status === 404) {
    steps.push({ title: "Sanal sunucu", detail: "Canlı config'te yok → 404", state: "err" })
    return steps
  }
  steps.push({ title: "Sanal sunucu çözüldü", detail: `config snapshot · ${kind ? KIND[kind as keyof typeof KIND]?.label : ""}`, state: "ok" })
  if (method !== "tools/call" || !a) return steps
  const denied = a.outcome === "denied"
  const grantDenied = denied && /grant|application/.test(a.decision)
  steps.push({ title: "ABAC (charter policy)", detail: grantDenied || !denied ? a.decision.split(";")[0] : a.decision, state: denied && !grantDenied ? "err" : "ok" })
  if (a.app) steps.push({ title: "Uygulama grant'i (canlı)", detail: grantDenied ? a.decision : a.decision.split(";")[1]?.trim() ?? "izinli", state: grantDenied ? "err" : denied ? "skip" : "ok" })
  if (denied) return steps
  steps.push({ title: "Rate limit", detail: a.outcome === "rate_limited" ? "limit aşıldı" : "token bucket: geçti", state: a.outcome === "rate_limited" ? "err" : "ok" })
  if (a.outcome === "rate_limited") return steps
  const up = res.spans.find((s) => s.name.startsWith("upstream."))
  const mesh = ["http", "grpc", "tchannel"].includes(a.kind)
  steps.push({ title: `Handler: ${up?.name ?? "upstream"}`, detail: `${mesh ? "Muttley üzerinden servis adıyla" : "MCP proxy"} → ${a.server}`, state: a.is_error ? "err" : "ok", ms: up?.duration_ms })
  const proj = res.response?.result?._meta?.["io.mcpgw/projection"]
  steps.push({ title: "Response projection", detail: proj ? `${proj.bytes_before} → ${proj.bytes_after} bayt` : "_fields yok", state: proj ? "ok" : "skip" })
  const red = Object.entries(a.redactions ?? {})
  steps.push({ title: "DLP / PII maskeleme", detail: red.length ? red.map(([k, n]) => `${k}×${n}`).join(", ") : "maskelenecek veri yok", state: red.length ? "ok" : "skip" })
  steps.push({ title: "Audit + metrik + trace", detail: `outcome ${a.outcome} · trace ${a.trace_id?.slice(0, 12)}…`, state: "ok", ms: a.latency_ms })
  return steps
}

export function Trace({ steps }: { steps: Step[] }) {
  return (
    <div className="trace">
      {steps.map((s, i) => (
        <div key={i} className={`trace-step ${s.state === "err" ? "err" : s.state === "skip" ? "skip" : ""}`}>
          <b>{String(i + 1).padStart(2, "0")}</b>
          <div><strong>{s.title}</strong><div className="muted" style={{ fontSize: 11 }}>{s.detail}</div></div>
          <small>{s.ms !== undefined ? `${s.ms} ms` : ""}</small>
        </div>
      ))}
    </div>
  )
}

export function Playground() {
  const { personas, persona, servers, tools } = useStore()
  const [who, setWho] = useState(persona?.key ?? "studio.agent")
  const live = servers.filter((s) => s.live)
  const [server, setServer] = useState("customer-management")
  const [method, setMethod] = useState("tools/call")
  const serverTools = tools.filter((t) => t.server === server && t.status !== "disabled" && t.live)
  const [tool, setTool] = useState("get_customer_profile")
  const [args, setArgs] = useState(pretty({ customer_id: "C001" }))
  const [fields, setFields] = useState("")
  const [res, setRes] = useState<RpcResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    if (!serverTools.find((t) => t.name === tool) && serverTools[0]) setTool(serverTools[0].name)
  }, [server, serverTools.length]) // eslint-disable-line react-hooks/exhaustive-deps
  const schema = useMemo(() => tools.find((t) => t.server === server && t.name === tool)?.input_schema, [tools, server, tool])
  useEffect(() => { if (schema) setArgs(pretty(exampleArgs(schema as any))) }, [server, tool]) // eslint-disable-line react-hooks/exhaustive-deps

  const send = async () => {
    setBusy(true); setError("")
    try {
      let params: unknown
      if (method === "tools/call") {
        const a = JSON.parse(args)
        if (fields.trim()) a._fields = fields.split(",").map((x) => x.trim()).filter(Boolean)
        params = { name: tool, arguments: a }
      } else if (method === "initialize") {
        params = { protocolVersion: "2025-11-25", capabilities: {}, clientInfo: { name: "akbank-playground", version: "1.0" } }
      }
      setRes(await api.rpc(who, server, rpcMsg(method, params)))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  const result = res?.response?.result
  const kind = servers.find((s) => s.name === server)?.kind

  return (
    <div className="split">
      <div className="card">
        <div className="card-head"><div><h2>MCP isteği</h2><p>Registry, seçilen kimlik için mock IdP'den token alır ve gateway'e gerçek JSON-RPC gönderir.</p></div></div>
        <div className="form">
          <div className="form-row">
            <div><label className="field-label">Kimlik</label>
              <select className="select input" value={who} onChange={(e) => setWho(e.target.value)}>
                {personas.map((p) => <option key={p.key} value={p.key}>{p.label}{p.app ? ` · app ${p.app}` : ""}</option>)}
              </select></div>
            <div><label className="field-label">Sanal sunucu</label>
              <select className="select input" value={server} onChange={(e) => setServer(e.target.value)}>
                {live.map((s) => <option key={s.name} value={s.name}>/{s.name}/mcp · {KIND[s.kind].label}</option>)}
              </select></div>
          </div>
          <div className="subtabs" style={{ margin: 0 }}>
            {["initialize", "tools/list", "tools/call"].map((m) => (
              <button key={m} className={`chip-btn ${method === m ? "active" : ""}`} onClick={() => setMethod(m)}>{m}</button>
            ))}
          </div>
          {method === "tools/call" && (
            <>
              <div><label className="field-label">Araç</label>
                <select className="select input" value={tool} onChange={(e) => setTool(e.target.value)}>
                  {serverTools.map((t) => <option key={t.name}>{t.name}</option>)}
                </select></div>
              <div><label className="field-label">Argümanlar</label><JsonEditor value={args} onChange={setArgs} /></div>
              <div><label className="field-label">Response projection (_fields, opsiyonel)</label>
                <input className="input mono" value={fields} onChange={(e) => setFields(e.target.value)} placeholder="name,segment  ya da  records[].loanId" /></div>
            </>
          )}
          {error && <p className="form-error">{error}</p>}
          <div className="btn-row"><button className="primary" disabled={busy} onClick={send}><Send />{busy ? "Gönderiliyor…" : `${method} gönder`}</button></div>
        </div>
      </div>
      <div className="stack">
        {res ? (
          <>
            <div className="facts">
              <Fact label="HTTP" value={res.http_status} />
              <Fact label="Gecikme" value={`${res.latency_ms} ms`} />
              <Fact label="Sonuç" value={res.audit?.outcome ?? (res.response?.error ? "error" : "ok")}
                accent={!!(result?.isError || res.audit?.outcome === "denied")} />
            </div>
            <div className="card">
              <div className="card-head"><div><h2>Yürütme izi</h2><p>Gateway'in her katmandaki kararı (audit kaydı + OpenTelemetry span'leri)</p></div>
                {res.trace_id && <Badge kind="muted">trace {res.trace_id.slice(0, 16)}</Badge>}</div>
              <Trace steps={buildTrace(res, method, kind)} />
            </div>
            <CodeBlock title="JSON-RPC cevabı" code={pretty(res.response)} />
          </>
        ) : <Empty title="Henüz istek yok" text="Soldan bir kimlik ve araç seçip gönder. Örnek: other.agent ile customer-management → reddedilir." />}
      </div>
    </div>
  )
}
