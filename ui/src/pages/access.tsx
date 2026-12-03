import { Fragment, useState } from "react"
import { Bot, Lock, Plus } from "lucide-react"
import { api } from "@/api"
import { useStore } from "@/store"
import { Badge, Dialog, StatusBadge } from "@/ui"

export function AccessManagement() {
  const { apps, tools, me, health, run } = useStore()
  const [onlyLive, setOnlyLive] = useState(true)
  const [create, setCreate] = useState(false)
  const admin = !!me?.is_admin
  const rows = tools.filter((t) => !onlyLive || t.status === "published" || t.apps.length)
  const servers = [...new Set(rows.map((t) => t.server))]
  const has = (app: string, server: string, tool: string) => {
    const g = apps.find((a) => a.name === app)?.grants[server] ?? []
    return g.includes(tool) || g.includes("*")
  }
  const wildcard = (app: string, server: string) => (apps.find((a) => a.name === app)?.grants[server] ?? []).includes("*")

  return (
    <div className="stack">
      <div className="repo-grid">
        {apps.map((a) => {
          const count = Object.values(a.grants).reduce((n, t) => n + t.length, 0)
          return (
            <article key={a.name} className="repo-card">
              <div className="repo-top">
                <span className="proto-icon"><Bot /></span>
                <div><p className="repo-owner">{a.owner_team}</p><h3 className="repo-title">{a.display_name}</h3></div>
                <span className="visibility">app: {a.name}</span>
              </div>
              <p className="repo-description">{a.description}</p>
              <div className="repo-tags">
                {Object.entries(a.grants).map(([s, t]) => <span key={s} className="tag">{s}: {t.includes("*") ? "tümü" : t.length}</span>)}
                {!count && <span className="tag">grant yok · varsayılan ret</span>}
              </div>
              <div className="repo-footer"><span className={`status ${count ? "ok" : "denied"}`}>{count ? `${count} izin` : "Erişim yok"}</span></div>
            </article>
          )
        })}
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>Uygulama × araç izinleri</h2>
            <p>Grant değişiklikleri release beklemez: gateway her çağrıda registry'ye sorar (fail-closed), listeleri 2 sn'de senkronlar. Grant sürümü v{health?.grants_version ?? "—"}.</p>
          </div>
          <div className="btn-row">
            <label className="check"><input type="checkbox" checked={onlyLive} onChange={(e) => setOnlyLive(e.target.checked)} />Yalnızca yayındaki araçlar</label>
            <button className="primary" disabled={!admin} title={admin ? "" : "platform-admins gerekir"} onClick={() => setCreate(true)}><Plus />Uygulama</button>
          </div>
        </div>
        {!admin && <p className="hint" style={{ marginTop: -6 }}><Lock size={12} /> Yalnızca platform yöneticisi izin verebilir. Şu an salt okunursun.</p>}
        <div className="table-wrap">
          <table className="grid matrix">
            <thead>
              <tr><th>Araç</th><th>Durum</th>{apps.map((a) => <th key={a.name} className="cell">{a.display_name}</th>)}</tr>
            </thead>
            <tbody>
              {servers.map((s) => (
                <Fragment key={s}>
                  <tr className="group">
                    <td colSpan={2}>{s} <span className="muted" style={{ fontWeight: 400 }}>· sunucu geneli (*)</span></td>
                    {apps.map((a) => (
                      <td key={a.name} className="cell">
                        <input type="checkbox" aria-label={`${a.name} ${s} tümü`} checked={wildcard(a.name, s)} disabled={!admin}
                          onChange={(e) => run(() => api.setGrant(a.name, s, "*", e.target.checked), `${a.display_name}: ${s} (tümü) ${e.target.checked ? "izin verildi" : "geri alındı"}`)} />
                      </td>
                    ))}
                  </tr>
                  {rows.filter((t) => t.server === s).map((t) => (
                    <tr key={t.name}>
                      <td className="mono" style={{ paddingLeft: 26 }}>{t.name}</td>
                      <td><StatusBadge status={t.status} /></td>
                      {apps.map((a) => (
                        <td key={a.name} className="cell">
                          <input type="checkbox" aria-label={`${a.name} ${t.server}.${t.name}`} checked={has(a.name, s, t.name)}
                            disabled={!admin || wildcard(a.name, s)} title={wildcard(a.name, s) ? "Sunucu geneli izinli" : ""}
                            onChange={(e) => run(() => api.setGrant(a.name, s, t.name, e.target.checked),
                              `${a.display_name}: ${t.name} ${e.target.checked ? "izin verildi" : "geri alındı"}`)} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
        <p className="hint" style={{ marginTop: 10 }}>
          İzin, ABAC politikasının yerine geçmez; ikisi birlikte uygulanır. Örneğin <Badge kind="muted">submit_loan_application</Badge> agent'lara
          tool-level deny ile kapalıdır, grant verilse bile çağrılamaz.
        </p>
      </div>
      <CreateApp open={create} onClose={() => setCreate(false)} />
    </div>
  )
}

function CreateApp({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { run } = useStore()
  const [f, setF] = useState({ name: "", display_name: "", owner_team: "", description: "" })
  return (
    <Dialog open={open} onClose={onClose} title="Uygulama kaydet" subtitle="Agent token'ları 'app' claim'i ile bu uygulamaya bağlanır">
      <div className="form">
        <div className="form-row">
          <div><label className="field-label">Slug</label><input className="input mono" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="hr-agent" /></div>
          <div><label className="field-label">Görünen ad</label><input className="input" value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} placeholder="HR Agent" /></div>
        </div>
        <div><label className="field-label">Sahip ekip</label><input className="input" value={f.owner_team} onChange={(e) => setF({ ...f, owner_team: e.target.value })} /></div>
        <div><label className="field-label">Açıklama</label><input className="input" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></div>
        <div className="dialog-actions">
          <button className="outline" onClick={onClose}>Vazgeç</button>
          <button className="primary" onClick={async () => { if (await run(() => api.createApp(f), `${f.display_name} kaydedildi (izinsiz)`)) onClose() }}>Kaydet</button>
        </div>
      </div>
    </Dialog>
  )
}
