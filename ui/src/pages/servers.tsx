import { useMemo, useState } from "react"
import { ArrowRight, Bot, CircleCheck, CircleDashed, Plus, Power, ShieldAlert, Wrench } from "lucide-react"
import { api, type Kind, type Server } from "@/api"
import { useStore } from "@/store"
import { Badge, CodeBlock, Dialog, Empty, JsonEditor, KIND, MiniSearch, StatusBadge, go, pretty } from "@/ui"

const FILTERS: (Kind | "all")[] = ["all", "http", "grpc", "tchannel", "native", "thirdparty"]

export function ServerRegistry() {
  const { servers, me } = useStore()
  const [q, setQ] = useState("")
  const [kind, setKind] = useState<Kind | "all">("all")
  const [open, setOpen] = useState<string | null>(null)
  const [register, setRegister] = useState(false)
  const shown = servers.filter((s) => (kind === "all" || s.kind === kind) &&
    (s.name + s.description + s.owner_team).toLowerCase().includes(q.toLowerCase()))
  const current = servers.find((s) => s.name === open) ?? null

  return (
    <>
      <div className="filter-row" style={{ borderBottom: 0, marginBottom: 16 }}>
        <div className="subtabs" style={{ margin: 0 }}>
          {FILTERS.map((k) => (
            <button key={k} className={`chip-btn ${kind === k ? "active" : ""}`} onClick={() => setKind(k)}>
              {k === "all" ? "Tümü" : KIND[k].label} <span className="tab-count">{k === "all" ? servers.length : servers.filter((s) => s.kind === k).length}</span>
            </button>
          ))}
        </div>
        <div className="filter-tools">
          <MiniSearch value={q} onChange={setQ} placeholder="Sunucu ara" />
          <button className="primary" disabled={!me?.can_register} title={me?.can_register ? "" : "mcp-registrar rolü gerekir"}
            onClick={() => setRegister(true)}><Plus />Sunucu kaydet</button>
        </div>
      </div>
      <div className="repo-grid">
        {shown.map((s) => <ServerCard key={s.name} s={s} onOpen={() => setOpen(s.name)} />)}
        {!shown.length && <Empty title="Sunucu bulunamadı" text="Filtreyi değiştir ya da keşfin tamamlanmasını bekle." />}
      </div>
      <ServerDialog server={current} onClose={() => setOpen(null)} />
      <RegisterDialog open={register} onClose={() => setRegister(false)} />
    </>
  )
}

function ServerCard({ s, onOpen }: { s: Server; onOpen: () => void }) {
  const K = KIND[s.kind]
  const on = s.tools.filter((t) => t.enabled).length
  return (
    <article className="repo-card">
      <div className="repo-top">
        <span className="proto-icon"><K.icon /></span>
        <div style={{ minWidth: 0 }}>
          <p className="repo-owner">{s.owner_team}</p>
          <h3 className="repo-title">{s.name}</h3>
        </div>
        <span className="visibility">{K.label}</span>
      </div>
      <p className="repo-description">{s.description || "Açıklama yok."}</p>
      <div className="repo-tags">
        <span className="tag">tier {s.tier}</span>
        <span className="tag">kaynak: {s.source}</span>
        <span className="tag">{K.wire}</span>
        {s.idl_hash && <span className="tag">idl {s.idl_hash.slice(0, 8)}</span>}
      </div>
      <div className="repo-stats">
        <span><Wrench />{on}/{s.tools.length} araç açık</span>
        <span><Bot />{s.agents.length} uygulama</span>
        <span className="mono">/{s.name}/mcp</span>
      </div>
      <div className="repo-footer">
        {s.live ? <span className="status ok"><CircleCheck />Yayında</span>
          : s.enabled ? <span className="status warn"><CircleDashed />Taslakta açık</span>
            : <span className="status idle"><CircleDashed />Kapalı</span>}
        <button className="wiki-link" onClick={onOpen}>Ayrıntılar <ArrowRight /></button>
      </div>
    </article>
  )
}

function ServerDialog({ server, onClose }: { server: Server | null; onClose: () => void }) {
  const { tools, canManage, canDecide, me, run } = useStore()
  const [tab, setTab] = useState<"tools" | "policy" | "connect">("tools")
  const [policy, setPolicy] = useState("")
  const [reason, setReason] = useState("")
  const s = server
  const statusOf = useMemo(() => new Map(tools.filter((t) => t.server === s?.name).map((t) => [t.name, t])), [tools, s?.name])
  if (!s) return <Dialog open={false} onClose={onClose} title="">{null}</Dialog>
  const manage = canManage(s.owner_team)
  const emergency = !!me && (me.is_admin || canDecide(s.owner_team))
  const persona = "studio.agent"
  return (
    <Dialog open onClose={onClose} wide title={s.name} subtitle={`${KIND[s.kind].label} · sahibi ${s.owner_team} · tier ${s.tier} · ${s.upstream}`}>
      <div className="subtabs">
        {(["tools", "policy", "connect"] as const).map((t) => (
          <button key={t} className={`chip-btn ${tab === t ? "active" : ""}`}
            onClick={() => { setTab(t); if (t === "policy") setPolicy(pretty(s.policy)) }}>
            {t === "tools" ? "Araçlar" : t === "policy" ? "Erişim politikası (ABAC)" : "Bağlan"}
          </button>
        ))}
      </div>
      {tab === "tools" && (
        <div className="table-wrap">
          <table className="grid">
            <thead><tr><th>Araç</th><th>Durum</th><th>Kaynak</th><th>Açıklama</th><th /></tr></thead>
            <tbody>
              {s.tools.map((t) => (
                <tr key={t.name}>
                  <td className="mono">{t.name}</td>
                  <td>{statusOf.get(t.name) && <StatusBadge status={statusOf.get(t.name)!.status} />}</td>
                  <td><span className="tag">{t.origin === "builder" ? "builder" : t.description_source}</span></td>
                  <td className="muted" style={{ maxWidth: 420 }}>{t.effective_description}</td>
                  <td style={{ textAlign: "right" }}>
                    <button className="outline small" disabled={!manage}
                      onClick={() => run(() => api.setTool(s.name, t.name, !t.enabled), `${t.name} taslakta ${t.enabled ? "kapatıldı" : "açıldı"}`)}>
                      {t.enabled ? "Kapat" : "Aç"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {tab === "policy" && (
        <div className="stack">
          <p className="muted" style={{ margin: 0 }}>
            Sunucu seviyesinde charter politikası, araç seviyesinde override. Önce deny, sonra allow. Uygulama agent'ları için
            ek olarak Erişim yönetimindeki grant gerekir. Kaydedince taslağa yazılır; yayın için talep açılmalıdır.
          </p>
          <JsonEditor value={policy} onChange={setPolicy} />
          <div className="btn-row">
            <button className="primary" disabled={!manage}
              onClick={() => run(() => api.policy(s.name, JSON.parse(policy)), "Politika taslağa yazıldı")}>Taslağa kaydet</button>
          </div>
        </div>
      )}
      {tab === "connect" && (
        <div className="stack">
          <CodeBlock title="Claude Code · tek sunucu" lang="bash"
            code={`TOKEN=$(python scripts/get_token.py --persona ${persona})\nclaude mcp add --transport http ${s.name} http://127.0.0.1:8080/${s.name}/mcp \\\n  --header "Authorization: Bearer $TOKEN"`} />
          <CodeBlock title="aifx · Code Mode" lang="bash"
            code={`python -m mcpgw.aifx login x --persona ${persona}\npython -m mcpgw.aifx mcp search "${s.name}"\npython -m mcpgw.aifx mcp schema ${s.name}.${s.tools[0]?.name ?? "<tool>"}`} />
        </div>
      )}
      <div className="dialog-actions" style={{ justifyContent: "space-between" }}>
        <div className="btn-row">
          {emergency && s.live && (
            <>
              <input className="input" style={{ width: 240 }} placeholder="Acil kapatma gerekçesi" value={reason} onChange={(e) => setReason(e.target.value)} />
              <button className="outline danger" onClick={() => run(() => api.emergencyDisable(s.name, reason), `${s.name} canlıdan çıkarıldı`)}>
                <ShieldAlert />Acil kapat
              </button>
            </>
          )}
        </div>
        <div className="btn-row">
          <button className="outline" onClick={() => { onClose(); go(`/catalog/tools?q=${s.name}`) }}>Araç kataloğunda aç</button>
          <button className="primary" disabled={!manage}
            onClick={() => run(() => api.setServer(s.name, !s.enabled), `Sunucu taslakta ${s.enabled ? "kapatıldı" : "açıldı"}`)}>
            <Power />{s.enabled ? "Taslakta kapat" : "Taslakta aç"}
          </button>
        </div>
      </div>
    </Dialog>
  )
}

function RegisterDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { me, run } = useStore()
  const [f, setF] = useState({ name: "", kind: "native", upstream: "http://127.0.0.1:8203/mcp", owner_team: "", description: "", tier: 3, audience: "" })
  const teams = me?.teams ?? []
  const set = (k: string, v: string | number) => setF((x) => ({ ...x, [k]: v }))
  return (
    <Dialog open={open} onClose={onClose} title="MCP sunucusu kaydet" subtitle="mcp-registrar rolü · yalnızca kendi ekibin adına · kapalı başlar">
      <div className="form">
        <div className="form-row">
          <div><label className="field-label">Ad (slug)</label><input className="input" value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="kart-limitleri" /></div>
          <div><label className="field-label">Tür</label>
            <select className="select input" value={f.kind} onChange={(e) => set("kind", e.target.value)}>
              <option value="native">Native MCP (ekibin kendi sunucusu)</option><option value="thirdparty">3P MCP (token exchange)</option>
            </select></div>
        </div>
        <div><label className="field-label">Upstream MCP URL</label><input className="input" value={f.upstream} onChange={(e) => set("upstream", e.target.value)} /></div>
        <div className="form-row">
          <div><label className="field-label">Sahip ekip</label>
            <select className="select input" value={f.owner_team} onChange={(e) => set("owner_team", e.target.value)}>
              <option value="">Seç…</option>{(me?.is_admin ? ["customer-team", "credit-team", "knowledge-team", ...teams] : teams).map((t) => <option key={t}>{t}</option>)}
            </select></div>
          <div><label className="field-label">Tier</label><input className="input" type="number" min={0} max={5} value={f.tier} onChange={(e) => set("tier", Number(e.target.value))} /></div>
        </div>
        {f.kind === "thirdparty" && (
          <div><label className="field-label">Token exchange audience</label><input className="input" value={f.audience} onChange={(e) => set("audience", e.target.value)} placeholder="jira" /></div>
        )}
        <div><label className="field-label">Açıklama</label><input className="input" value={f.description} onChange={(e) => set("description", e.target.value)} /></div>
        <p className="hint">Sunucu kaydedilince politikası "yalnızca sahip ekip" olur. AutoCrawler bir sonraki turda listTools ile araçlarını çeker.</p>
        <div className="dialog-actions">
          <button className="outline" onClick={onClose}>Vazgeç</button>
          <button className="primary" onClick={async () => {
            const body: Record<string, unknown> = { ...f }
            if (f.kind !== "thirdparty") delete body.audience
            const ok = await run(() => api.register(body), `${f.name} kaydedildi (kapalı)`)
            if (ok) onClose()
          }}><Badge kind="brand">draft</Badge>Kaydet</button>
        </div>
      </div>
    </Dialog>
  )
}
