import { useMemo, useState } from "react"
import { Hammer } from "lucide-react"
import { api } from "@/api"
import { useStore } from "@/store"
import { CodeBlock, JsonEditor, go, pretty } from "@/ui"

const DEFAULT_SCHEMA = { type: "object", properties: { customer_id: { type: "string", description: "Customer number, e.g. C001" } }, required: ["customer_id"] }

export function ToolBuilder() {
  const { servers, canManage, run } = useStore()
  const http = servers.filter((s) => s.kind === "http")
  const [server, setServer] = useState("customer-management")
  const [name, setName] = useState("list_customer_cards")
  const [method, setMethod] = useState("GET")
  const [path, setPath] = useState("/customers/{customer_id}/cards")
  const [desc, setDesc] = useState("List the cards of a customer: card id, type, limit and status. Card numbers are masked.")
  const [schema, setSchema] = useState(pretty(DEFAULT_SCHEMA))
  const [query, setQuery] = useState("")
  const [bodyParams, setBodyParams] = useState("")
  const srv = servers.find((s) => s.name === server)
  const manage = !!srv && canManage(srv.owner_team)

  const preview = useMemo(() => {
    let input: unknown = "(geçersiz JSON)"
    try { input = JSON.parse(schema) } catch { /* gösterimde belirtilir */ }
    return {
      mcp_tool: { name, description: desc, inputSchema: input },
      binding: {
        method, path, query_params: query.split(",").map((x) => x.trim()).filter(Boolean),
        ...(bodyParams.trim() ? { body_params: bodyParams.split(",").map((x) => x.trim()).filter(Boolean) } : {}),
        via: "Muttley (Rpc-Service: " + server + ")",
      },
      endpoint: `POST /${server}/mcp  ->  tools/call ${name}`,
    }
  }, [name, desc, schema, method, path, query, bodyParams, server])

  return (
    <div className="split">
      <div className="card">
        <div className="card-head"><div><h2>REST operasyonunu araca çevir</h2><p>Araç kapalı ve taslak olarak oluşur; yayın için talep açılmalıdır.</p></div></div>
        <div className="form">
          <div className="form-row">
            <div><label className="field-label">Sunucu (REST)</label>
              <select className="select input" value={server} onChange={(e) => setServer(e.target.value)}>
                {http.map((s) => <option key={s.name} value={s.name}>{s.name} · {s.owner_team}</option>)}
              </select></div>
            <div><label className="field-label">Araç adı</label><input className="input mono" value={name} onChange={(e) => setName(e.target.value)} /></div>
          </div>
          <div><label className="field-label">HTTP method ve path</label>
            <div className="input-group">
              <select className="select input" value={method} onChange={(e) => setMethod(e.target.value)}>
                {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => <option key={m}>{m}</option>)}
              </select>
              <input className="input mono" value={path} onChange={(e) => setPath(e.target.value)} />
            </div>
            <p className="hint">Path içindeki {"{yer_tutucu}"}'lar argümanlardan doldurulur.</p></div>
          <div><label className="field-label">Açıklama (agent'ın okuyacağı)</label><textarea className="textarea" style={{ fontFamily: "var(--font)", minHeight: 70 }} value={desc} onChange={(e) => setDesc(e.target.value)} /></div>
          <div className="form-row">
            <div><label className="field-label">Query parametreleri</label><input className="input mono" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="city, limit" /></div>
            <div><label className="field-label">Body parametreleri</label><input className="input mono" value={bodyParams} onChange={(e) => setBodyParams(e.target.value)} placeholder="(POST/PUT için)" /></div>
          </div>
          <div><label className="field-label">Giriş JSON şeması</label><JsonEditor value={schema} onChange={setSchema} /></div>
          {!manage && <p className="form-error">Bu sunucuya araç eklemek için {srv?.owner_team ?? "sahip"} ekibinde olmalısın.</p>}
          <div className="btn-row">
            <button className="primary" disabled={!manage} onClick={async () => {
              let input_schema
              try { input_schema = JSON.parse(schema) } catch { return }
              const ok = await run(() => api.buildTool(server, {
                name, description: desc, method, path, input_schema,
                query_params: preview.binding.query_params, body_params: bodyParams.trim() ? preview.binding.body_params : null,
              }), `${name} taslak olarak oluşturuldu`)
              if (ok) go(`/catalog/tools?q=${name}`)
            }}><Hammer />Taslak kaydet</button>
          </div>
        </div>
      </div>
      <div className="stack">
        <CodeBlock title="Önizleme · MCP araç tanımı + binding" code={pretty(preview)} />
        <div className="card">
          <h3>Neden kod yok?</h3>
          <p className="muted" style={{ fontSize: 13, margin: 0 }}>
            Gateway, binding'e göre argümanları path/query/body'ye yerleştirir ve isteği Muttley üzerinden servise iletir.
            Servis hiç değişmez. Cevaptaki PII (TCKN, kart, IBAN, telefon, e-posta) DLP katmanında maskelenir; agent
            istersen <code className="inline-code">_fields</code> ile yalnızca gereken alanları alır.
          </p>
        </div>
      </div>
    </div>
  )
}
