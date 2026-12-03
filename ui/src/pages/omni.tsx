import { useState } from "react"
import { ArrowRight, Compass, Play, Search } from "lucide-react"
import { api, rpcMsg, type RpcResult } from "@/api"
import { useStore } from "@/store"
import { Badge, CodeBlock, Empty, Fact, JsonEditor, pretty } from "@/ui"
import { Trace, buildTrace } from "@/pages/playground"

type SrvHit = { name: string; description: string; kind: string; tools: number }
type ToolHit = { name: string; description: string }

export function OmniPage() {
  const { personas, persona, tools } = useStore()
  const [who, setWho] = useState(persona?.key ?? "studio.agent")
  const [query, setQuery] = useState("credit history")
  const [srvs, setSrvs] = useState<SrvHit[] | null>(null)
  const [server, setServer] = useState("")
  const [toolHits, setToolHits] = useState<ToolHit[] | null>(null)
  const [tool, setTool] = useState("")
  const [schema, setSchema] = useState<Record<string, any> | null>(null)
  const [args, setArgs] = useState("{}")
  const [fields, setFields] = useState("")
  const [result, setResult] = useState<RpcResult | null>(null)
  const [bytes, setBytes] = useState(0)
  const [err, setErr] = useState("")

  const call = async (name: string, a: Record<string, unknown>) => {
    setErr("")
    const r = await api.rpc(who, "omni", rpcMsg("tools/call", { name, arguments: a }))
    const res = r.response?.result
    setBytes((b) => b + JSON.stringify(res ?? {}).length)
    if (!res || res.isError) {
      setErr(res?.content?.[0]?.text ?? r.response?.error?.message ?? `HTTP ${r.http_status}`)
      return { r, data: null }
    }
    return { r, data: res.structuredContent }
  }
  const reset = () => { setSrvs(null); setServer(""); setToolHits(null); setTool(""); setSchema(null); setResult(null); setBytes(0) }

  const totalSchemas = JSON.stringify(tools.filter((t) => t.status === "published").map((t) => t.input_schema)).length

  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <div><h2>Omni MCP · tek endpoint</h2><p><span className="mono">POST /omni/mcp</span> yalnızca 4 meta araç sunar; şema yalnızca gerektiğinde bağlama girer. Keşif çağıranın erişimiyle sınırlıdır.</p></div>
          <Badge kind="info" icon={Compass}>artımlı keşif</Badge>
        </div>
        <div className="form-row">
          <div><label className="field-label">Kimlik</label>
            <select className="select input" value={who} onChange={(e) => { setWho(e.target.value); reset() }}>
              {personas.map((p) => <option key={p.key} value={p.key}>{p.label}{p.app ? ` · app ${p.app}` : ""}</option>)}
            </select></div>
          <div><label className="field-label">Niyet (sorgu)</label>
            <div className="input-group">
              <input className="input" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="ör. müşteri profili, kredi geçmişi, kvkk" />
              <button className="primary" onClick={async () => {
                reset()
                const { data } = await call("discover_servers", { query })
                setSrvs(data?.servers ?? [])
              }}><Search />discover_servers</button>
            </div></div>
        </div>
      </div>

      <div className="facts">
        <Fact label="Bağlama giren" value={`${bytes} B`} sub="bu oturumda Omni cevapları" accent />
        <Fact label="Tüm şemalar" value={`${totalSchemas} B`} sub="her sunucuyu ayrı bağlasaydın" />
        <Fact label="Adım" value={[srvs, toolHits, schema, result].filter(Boolean).length + "/4"} />
      </div>
      {err && <p className="form-error">{err}</p>}

      <div className="steps">
        <div className="step">
          <span className="step-num">01 · discover_servers</span>
          {srvs === null ? <p>Sorgu ile başla.</p> : srvs.length ? srvs.map((s) => (
            <button key={s.name} className={`persona ${server === s.name ? "active" : ""}`} style={{ gridTemplateColumns: "1fr auto" }}
              onClick={async () => {
                setServer(s.name); setTool(""); setSchema(null); setResult(null)
                const { data } = await call("discover_tools", { server: s.name })
                setToolHits(data?.tools ?? [])
              }}>
              <span><strong className="mono">{s.name}</strong><small>{s.description}</small></span><span className="tag">{s.tools} araç</span>
            </button>
          )) : <Empty title="Erişebildiğin sunucu yok" text="Bu kimliğin grant'i yoksa Omni hiçbir şey göstermez." />}
        </div>
        <div className="step">
          <span className="step-num">02 · discover_tools</span>
          {toolHits === null ? <p>Bir sunucu seç.</p> : toolHits.map((t) => (
            <button key={t.name} className={`persona ${tool === t.name ? "active" : ""}`} style={{ gridTemplateColumns: "1fr auto" }}
              onClick={async () => {
                setTool(t.name); setResult(null)
                const { data } = await call("get_tool_schema", { server, tool: t.name })
                setSchema(data?.inputSchema ?? null)
                const req: Record<string, unknown> = {}
                for (const k of data?.inputSchema?.required ?? []) req[k] = k.toLowerCase().includes("customer") ? "C001" : k === "doc_id" ? "DOC-101" : k === "query" ? query : ""
                setArgs(pretty(req))
              }}>
              <span><strong className="mono">{t.name}</strong><small>{t.description}</small></span><ArrowRight size={16} />
            </button>
          ))}
        </div>
        <div className="step">
          <span className="step-num">03 · get_tool_schema</span>
          {schema ? <CodeBlock title={`${server}.${tool}`} code={pretty(schema)} /> : <p>Bir araç seç.</p>}
        </div>
        <div className="step">
          <span className="step-num">04 · invoke_tool</span>
          {schema ? (
            <>
              <JsonEditor value={args} onChange={setArgs} />
              <input className="input mono" value={fields} onChange={(e) => setFields(e.target.value)} placeholder="_fields (opsiyonel)" />
              <button className="primary" onClick={async () => {
                let a
                try { a = JSON.parse(args) } catch { return }
                if (fields.trim()) a._fields = fields.split(",").map((x: string) => x.trim()).filter(Boolean)
                const { r } = await call("invoke_tool", { server, tool, arguments: a })
                setResult(r)
              }}><Play />invoke_tool</button>
            </>
          ) : <p>Şema bekleniyor.</p>}
        </div>
      </div>

      {result && (
        <div className="split">
          <div className="card"><div className="card-head"><div><h2>Yürütme izi</h2><p>Omni, normal çağrılarla aynı zinciri kullanır</p></div></div>
            <Trace steps={buildTrace(result, "tools/call")} /></div>
          <CodeBlock title="invoke_tool cevabı" code={pretty(result.response?.result?.structuredContent ?? result.response)} />
        </div>
      )}
    </div>
  )
}
