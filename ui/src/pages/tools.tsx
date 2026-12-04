import { useEffect, useState } from "react"
import { FileJson, Send } from "lucide-react"
import { api, type ToolStatus } from "@/api"
import { useStore } from "@/store"
import { Dialog, Empty, JsonEditor, KIND, MiniSearch, StatusBadge, pretty, queryParam } from "@/ui"

const STATUSES: (ToolStatus | "all")[] = ["all", "published", "draft", "pending", "disabled"]
const LABEL: Record<string, string> = { all: "Tümü", published: "Yayında", draft: "Taslak", pending: "Onay bekliyor", disabled: "Kapalı" }

export function ToolCatalog() {
  const { tools, servers, canManage, run } = useStore()
  const [q, setQ] = useState(queryParam("q"))
  const [status, setStatus] = useState<ToolStatus | "all">("all")
  const [editing, setEditing] = useState<{ server: string; tool: string } | null>(null)
  const shown = tools.filter((t) => (status === "all" || t.status === status) &&
    `${t.server} ${t.name} ${t.description}`.toLowerCase().includes(q.toLowerCase()))

  return (
    <>
      <div className="filter-row" style={{ borderBottom: 0, marginBottom: 16 }}>
        <div className="subtabs" style={{ margin: 0 }}>
          {STATUSES.map((s) => (
            <button key={s} className={`chip-btn ${status === s ? "active" : ""}`} onClick={() => setStatus(s)}>
              {LABEL[s]} <span className="tab-count">{s === "all" ? tools.length : tools.filter((t) => t.status === s).length}</span>
            </button>
          ))}
        </div>
        <div className="filter-tools"><MiniSearch value={q} onChange={setQ} placeholder="Araç, sunucu ya da açıklama ara" /></div>
      </div>
      <div className="table-wrap">
        <table className="grid">
          <thead>
            <tr><th>Araç</th><th>Sunucu</th><th>Protokol</th><th>Durum</th><th>Uygulamalar</th><th>Kaynak</th><th /></tr>
          </thead>
          <tbody>
            {shown.map((t) => {
              const manage = canManage(t.owner_team)
              return (
                <tr key={`${t.server}.${t.name}`}>
                  <td>
                    <div className="mono" style={{ fontWeight: 600 }}>{t.name}</div>
                    <div className="muted" style={{ fontSize: 12, maxWidth: 460 }}>{t.description}</div>
                  </td>
                  <td><span className="mono">{t.server}</span><div className="muted" style={{ fontSize: 11 }}>{t.owner_team} · tier {t.tier}</div></td>
                  <td><span className="tag">{KIND[t.server_kind].label}</span></td>
                  <td><StatusBadge status={t.status} />{t.pending_release && <div className="muted" style={{ fontSize: 11 }}>talep #{t.pending_release}</div>}
                    {t.enabled && !servers.find((s) => s.name === t.server)?.enabled && (
                      <div style={{ fontSize: 11, color: "var(--amber)" }}>sunucu taslakta kapalı</div>)}</td>
                  <td>{t.apps.length ? t.apps.map((a) => <span key={a} className="tag" style={{ marginRight: 4 }}>{a}</span>) : <span className="muted">—</span>}</td>
                  <td><span className="tag">{t.origin === "builder" ? "builder" : t.description_source.split(":")[0]}</span>{t.has_overrides && <span className="tag">override</span>}</td>
                  <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                    <div className="btn-row" style={{ justifyContent: "flex-end" }}>
                      <button className="outline small" onClick={() => setEditing({ server: t.server, tool: t.name })}><FileJson />İncele</button>
                      <button className="outline small" disabled={!manage || t.status === "pending"}
                        onClick={() => run(() => api.setTool(t.server, t.name, !t.enabled), `${t.name} taslakta ${t.enabled ? "kapatıldı" : "açıldı"}`)}>
                        {t.enabled ? "Kapat" : "Aç"}
                      </button>
                      {t.status === "draft" && (
                        <button className="primary small" disabled={!manage}
                          onClick={() => run(() => api.propose(`${t.server}.${t.name}`), "Değişiklik talebi açıldı")}>
                          <Send />Talep aç
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
        {!shown.length && <div style={{ padding: 16 }}><Empty title="Araç bulunamadı" /></div>}
      </div>
      <p className="hint" style={{ marginTop: 10 }}>
        "Talep aç" çalışma kopyasındaki tüm farkı (yalnızca bu aracı değil) dondurur; diff'i Onay merkezinde görürsün.
      </p>
      <ToolEditor target={editing} onClose={() => setEditing(null)} />
    </>
  )
}

/** Uber Figure 4: sunucu araç listesi + seçili aracın yapılandırma JSON editörü. */
export function ToolEditor({ target, onClose }: { target: { server: string; tool: string } | null; onClose: () => void }) {
  const { servers, tools, canManage, run } = useStore()
  const srv = servers.find((s) => s.name === target?.server)
  const [sel, setSel] = useState(target?.tool ?? "")
  const [text, setText] = useState("")
  useEffect(() => setSel(target?.tool ?? ""), [target])
  const tool = srv?.tools.find((t) => t.name === sel)
  useEffect(() => {
    if (tool) setText(pretty({ description: tool.effective_description, input_schema: tool.effective_input_schema, binding: tool.effective_binding }))
  }, [tool?.name, srv?.name]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!srv || !target) return <Dialog open={false} onClose={onClose} title="">{null}</Dialog>
  const manage = canManage(srv.owner_team)
  const status = tools.find((t) => t.server === srv.name && t.name === sel)?.status
  return (
    <Dialog open onClose={onClose} wide title={`${srv.name} · araç yapılandırması`}
      subtitle={`${KIND[srv.kind].label} · ${srv.owner_team} · düzenlemeler taslağa yazılır, crawler ezmez`}>
      <div className="tool-editor">
        <div className="tool-pane">
          {srv.tools.map((t) => (
            <button key={t.name} className={t.name === sel ? "active" : ""} onClick={() => setSel(t.name)}>
              {t.name}<small>{t.enabled ? "açık" : "kapalı"} · {t.origin}</small>
            </button>
          ))}
        </div>
        <div className="tool-main">
          {tool ? (
            <>
              <div className="btn-row" style={{ justifyContent: "space-between" }}>
                <div className="btn-row"><strong className="mono">{tool.name}</strong>{status && <StatusBadge status={status} />}</div>
                <span className="tag">açıklama kaynağı: {tool.description_override ? "sahip" : tool.description_source}</span>
              </div>
              <JsonEditor value={text} onChange={setText} />
              <p className="hint">
                <b>description</b>: agent'ın göreceği metin · <b>input_schema</b>: JSON Schema (type: object) ·
                <b> binding</b>: upstream eşlemesi (REST: method/path, gRPC/Thrift: service/method). Gateway her araca
                opsiyonel <code className="inline-code">_fields</code> (response projection) ekler.
              </p>
              <div className="btn-row">
                <button className="primary" disabled={!manage} onClick={() => {
                  let body
                  try { body = JSON.parse(text) } catch { return }
                  const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)
                  run(() => api.toolConfig(srv.name, tool.name, {
                    description: same(body.description, tool.description) ? null : body.description,
                    input_schema: same(body.input_schema, tool.input_schema) ? null : body.input_schema,
                    binding: same(body.binding, tool.binding) ? null : body.binding,
                  }), "Taslak kaydedildi")
                }}>Taslağa kaydet</button>
                <button className="outline" disabled={!manage}
                  onClick={() => run(() => api.toolConfig(srv.name, tool.name, { description: null, input_schema: null, binding: null }),
                    "Override'lar kaldırıldı")}>Override'ları kaldır</button>
                <button className="outline" disabled={!manage}
                  onClick={() => run(() => api.setTool(srv.name, tool.name, !tool.enabled), "Güncellendi")}>{tool.enabled ? "Taslakta kapat" : "Taslakta aç"}</button>
              </div>
            </>
          ) : <Empty title="Bir araç seç" />}
        </div>
      </div>
    </Dialog>
  )
}
