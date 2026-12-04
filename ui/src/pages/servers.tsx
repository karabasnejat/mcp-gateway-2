import { useEffect, useMemo, useState } from "react"
import { ArrowRight, Bot, CircleCheck, CircleDashed, Plus, Power, ShieldAlert, Wrench } from "lucide-react"
import { api, type Kind, type Server } from "@/api"
import { useStore } from "@/store"
import { CodeBlock, Dialog, Empty, JsonEditor, KIND, MiniSearch, StatusBadge, go, pretty } from "@/ui"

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

export function ServerCard({ s, onOpen }: { s: Server; onOpen: () => void }) {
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
          {manage && s.source === "manual" && !s.live && (
            <button className="outline danger" onClick={async () => {
              if (await run(() => api.deregister(s.name), `${s.name} kaydı silindi`)) onClose()
            }}>Kaydı sil</button>
          )}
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

const KIND_PRESET: Record<string, { upstream: string; hint: string }> = {
  http: { upstream: "http://127.0.0.1:8105", hint: "Servisin taban adresi. Araçlar OpenAPI belgesinden çıkarılır; çağrılar Muttley üzerinden gider." },
  native: { upstream: "http://127.0.0.1:8204/mcp", hint: "Ekibin MCP sunucusunun Streamable HTTP adresi. Araçlar listTools ile çekilir." },
  thirdparty: { upstream: "https://mcp.example.com/mcp", hint: "Dış sağlayıcının MCP adresi. Kullanıcı token'ı RFC 8693 ile o audience için takas edilir." },
}

/** Sunucu kayıt sihirbazı: ekip kendi servisini (REST/OpenAPI, native MCP ya da 3P) gateway'e kaydeder. */
export function RegisterDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { me, teams, run } = useStore()
  const myTeams = me?.is_admin ? teams.filter((t) => t.kind === "service").map((t) => t.key) : (me?.teams ?? [])
  const blank = { name: "", kind: "http", upstream: KIND_PRESET.http.upstream, openapi_url: "", owner_team: myTeams[0] ?? "",
    description: "", tier: 2, audience: "", allow_apps: true }
  const [f, setF] = useState(blank)
  const [done, setDone] = useState<string | null>(null)
  const set = (k: string, v: string | number | boolean) => setF((x) => ({ ...x, [k]: v }))
  const close = () => { setDone(null); setF(blank); onClose() }
  useEffect(() => {
    if (open && !f.owner_team && myTeams[0]) set("owner_team", myTeams[0])
  }, [open, myTeams.join(",")]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Dialog open={open} onClose={close} title={done ? "Kayıt tamamlandı" : "Sunucu kaydet"}
      subtitle="mcp-registrar rolü · yalnızca kendi ekibin adına · sunucu ve araçlar kapalı başlar">
      {done ? (
        <div className="stack">
          <p style={{ margin: 0 }}><b className="mono">{done}</b> taslak olarak kaydedildi. Sonraki adımlar:</p>
          <ul className="checklist">
            <li className="done"><span className="ck">1</span><span><strong>Kayıt</strong><small>Sunucu kapalı, politika: {f.allow_apps ? "ekip + izinli uygulamalar" : "yalnızca ekip"}</small></span><span /></li>
            <li className="current"><span className="ck">2</span><span><strong>Keşif</strong><small>AutoCrawler en geç 30 sn içinde araçları bulur; beklemek istemezsen şimdi tara.</small></span>
              <button className="outline small" onClick={() => run(() => api.scan(), "Scan now sinyali gönderildi")}>Şimdi tara</button></li>
            <li><span className="ck">3</span><span><strong>Araçları taslakta aç</strong><small>Araç kataloğunda istediğin araçları aç, açıklamaları gözden geçir.</small></span><span /></li>
            <li><span className="ck">4</span><span><strong>Değişiklik talebi + sahip onayı</strong><small>Ekibinin servis sahibi diff'i onaylayınca yayına çıkar.</small></span><span /></li>
            <li><span className="ck">5</span><span><strong>Uygulama erişimi</strong><small>Uygulama sahipleri erişim talep eder, platform ekibi onaylar.</small></span><span /></li>
          </ul>
          <div className="dialog-actions">
            <button className="outline" onClick={() => { close(); go(`/catalog/tools?q=${done}`) }}>Araç kataloğunu aç</button>
            <button className="primary" onClick={() => { close(); go("/") }}>Panoma dön</button>
          </div>
        </div>
      ) : (
        <div className="form">
          <div>
            <label className="field-label">Sunucu türü</label>
            <div className="subtabs" style={{ margin: 0 }}>
              {(["http", "native", "thirdparty"] as const).map((k) => (
                <button key={k} className={`chip-btn ${f.kind === k ? "active" : ""}`}
                  onClick={() => setF((x) => ({ ...x, kind: k, upstream: KIND_PRESET[k].upstream }))}>
                  {k === "http" ? "REST servisi (OpenAPI)" : k === "native" ? "Native MCP sunucusu" : "3. parti MCP"}
                </button>
              ))}
            </div>
          </div>
          <div className="form-row">
            <div><label className="field-label">Ad (slug)</label>
              <input className="input mono" value={f.name} onChange={(e) => set("name", e.target.value)} placeholder={f.kind === "http" ? "cards-service" : "fx-markets"} />
              <p className="hint">Gateway'de /{f.name || "<ad>"}/mcp olur.</p></div>
            <div><label className="field-label">Sahip ekip</label>
              <select className="select input" value={f.owner_team} onChange={(e) => set("owner_team", e.target.value)}>
                {myTeams.map((t) => <option key={t} value={t}>{teams.find((x) => x.key === t)?.name ?? t}</option>)}
              </select></div>
          </div>
          <div><label className="field-label">{f.kind === "http" ? "Servis adresi" : "MCP endpoint"}</label>
            <input className="input mono" value={f.upstream} onChange={(e) => set("upstream", e.target.value)} />
            <p className="hint">{KIND_PRESET[f.kind].hint}</p></div>
          {f.kind === "http" && (
            <div><label className="field-label">OpenAPI adresi (opsiyonel)</label>
              <input className="input mono" value={f.openapi_url} onChange={(e) => set("openapi_url", e.target.value)} placeholder={`${f.upstream.replace(/\/$/, "")}/openapi.json`} /></div>
          )}
          {f.kind === "thirdparty" && (
            <div><label className="field-label">Token exchange audience</label><input className="input" value={f.audience} onChange={(e) => set("audience", e.target.value)} placeholder="jira" /></div>
          )}
          <div className="form-row">
            <div><label className="field-label">Açıklama</label><input className="input" value={f.description} onChange={(e) => set("description", e.target.value)} placeholder="Agent'ların göreceği kısa tanım" /></div>
            <div><label className="field-label">Tier (0 = en kritik)</label><input className="input" type="number" min={0} max={5} value={f.tier} onChange={(e) => set("tier", Number(e.target.value))} /></div>
          </div>
          <label className="check"><input type="checkbox" checked={f.allow_apps} onChange={(e) => set("allow_apps", e.target.checked)} />
            Kayıtlı uygulamaların agent'ları da kullanabilsin (yine de araç bazında erişim izni gerekir)</label>
          <div className="dialog-actions">
            <button className="outline" onClick={close}>Vazgeç</button>
            <button className="primary" disabled={!f.name || !f.owner_team || !f.upstream} onClick={async () => {
              const body: Record<string, unknown> = { ...f }
              if (f.kind !== "thirdparty") delete body.audience
              if (f.kind !== "http" || !f.openapi_url) delete body.openapi_url
              const ok = await run(() => api.register(body), `${f.name} kaydedildi (kapalı)`)
              if (ok) setDone(f.name)
            }}>Kaydet</button>
          </div>
        </div>
      )}
    </Dialog>
  )
}
