import { useEffect, useMemo, useState, type ReactNode } from "react"
import {
  Activity, ArrowRight, Bot, CircleCheck, CircleX, ClipboardCheck, Hammer, KeyRound, Plus, Radar, ShieldAlert, Users,
} from "lucide-react"
import { api, type AuditEvent, type CallRecord, type Server } from "@/api"
import { useStore } from "@/store"
import { Avatar, Badge, Empty, Fact, ROLE_LABEL, ago, go } from "@/ui"
import { RegisterDialog, ServerCard } from "@/pages/servers"
import { AccessRequestsPanel, RequestAccessForm } from "@/pages/access"
import { Overview } from "@/pages/overview"

function useCalls(): CallRecord[] {
  const [calls, setCalls] = useState<CallRecord[]>([])
  useEffect(() => {
    const load = () => api.observability().then((o) => setCalls(o.calls)).catch(() => {})
    load()
    const id = setInterval(load, 5000)
    return () => clearInterval(id)
  }, [])
  return calls
}

function greeting() {
  const h = new Date().getHours()
  return h < 12 ? "Günaydın" : h < 18 ? "İyi günler" : "İyi akşamlar"
}

function DashHead({ team, actions }: { team: string; actions?: ReactNode }) {
  const { me } = useStore()
  if (!me) return null
  const first = me.name.split(" ")[0]
  return (
    <div className="wrap dash-head">
      <div className="who">
        <Avatar name={me.name} team={team} size={56} />
        <div>
          <p className="eyebrow" style={{ margin: 0 }}>{me.team_names[team] ?? team}</p>
          <h1>{greeting()}, {first}</h1>
          <p>{me.title} · {ROLE_LABEL[me.role] ?? me.role}</p>
        </div>
      </div>
      <div className="btn-row">{actions}</div>
    </div>
  )
}

export function Dashboard() {
  const { me } = useStore()
  if (!me) return null
  if (me.is_admin) return <AdminDashboard />
  if (me.role === "app_owner") return <AppOwnerDashboard />
  const team = me.teams.find((t) => me.team_names[t]) ?? me.teams[0]
  if (team) return <TeamDashboard team={team} />
  return <Overview />
}

// ---------------------------------------------------------------- platform yöneticisi

function AdminDashboard() {
  const { servers, tools, releases, accessRequests, health, teams, apps } = useStore()
  const calls = useCalls()
  const [audit, setAudit] = useState<AuditEvent[]>([])
  useEffect(() => { api.audit().then((a) => setAudit(a.slice(0, 10))).catch(() => {}) }, [releases.length, accessRequests.length])
  const pendingReq = accessRequests.filter((r) => r.status === "pending").length
  const pendingRel = releases.filter((r) => r.status === "pending").length
  const denied = calls.filter((c) => c.outcome !== "ok").length
  return (
    <div className="view">
      <DashHead team="ai-platform" actions={<>
        <button className="outline" onClick={() => go("/governance/access")}><KeyRound />Erişim matrisi</button>
        <button className="outline" onClick={() => go("/catalog/servers")}><ShieldAlert />Acil kapatma</button>
        <button className="primary" onClick={() => go("/governance/audit")}><Activity />Denetim kaydı</button>
      </>} />
      <section className="catalog" style={{ paddingTop: 24 }}>
        <div className="wrap stack">
          <div className="facts">
            <Fact label="Canlı release" value={`#${health?.live_release ?? "—"}`} accent sub={health?.gateways.every((g) => g.in_sync) ? "tüm replikalar senkron" : "senkronlanıyor"} />
            <Fact label="Yayında sunucu" value={servers.filter((s) => s.live).length} sub={`${servers.length} kayıtlı`} />
            <Fact label="Yayında araç" value={tools.filter((t) => t.status === "published").length} sub={`${apps.length} uygulama`} />
            <Fact label="Erişim talebi" value={pendingReq} sub="kararını bekliyor" accent={pendingReq > 0} />
            <Fact label="Değişiklik talebi" value={pendingRel} sub="sahip ekiplerde" />
            <Fact label="Reddedilen çağrı" value={denied} sub={`${calls.length} çağrı içinde`} />
          </div>
          <AccessRequestsPanel only="pending" title="Kararını bekleyen erişim talepleri" />
          <div className="split wide-left">
            <div className="card">
              <div className="card-head"><div><h2>Ekipler</h2><p>Servis sahipliği ekiplerde; iki ekip henüz kayıt yapmadı</p></div><Users /></div>
              <div className="team-grid">
                {teams.filter((t) => t.kind !== "platform").map((t) => (
                  <div key={t.key} className="fact" style={{ display: "grid", gap: 6 }}>
                    <div className="btn-row" style={{ justifyContent: "space-between" }}>
                      <strong style={{ fontSize: 15, marginTop: 0 }}>{t.name}</strong>
                      {t.kind === "consumer" ? <Badge kind="info">tüketici</Badge> : t.servers.length ? <Badge kind="ok">{t.servers.length} sunucu</Badge> : <Badge kind="warn">kayıt yok</Badge>}
                    </div>
                    <span>{t.kind === "consumer" ? `${apps.filter((a) => a.owner_team === t.key).length} uygulama` : `${t.tools_enabled}/${t.tools} araç açık`}</span>
                    <div className="btn-row" style={{ gap: 4 }}>{t.members.map((m) => <span key={m.key} title={`${m.name} · ${m.title}`}><Avatar name={m.name} team={t.key} size={26} /></span>)}</div>
                  </div>
                ))}
              </div>
            </div>
            <div className="stack">
              <div className="card">
                <div className="card-head"><div><h2>Bileşen sağlığı</h2></div></div>
                {(health?.components ?? []).map((c) => (
                  <div key={c.key} className="btn-row" style={{ justifyContent: "space-between", padding: "6px 0", borderBottom: "1px solid var(--line)" }}>
                    <span style={{ fontSize: 13 }}>{c.name}<span className="muted" style={{ fontSize: 11 }}> {c.detail ?? ""}</span></span>
                    {c.ok ? <span className="status ok"><CircleCheck /></span> : <span className="status denied"><CircleX /></span>}
                  </div>
                ))}
              </div>
              <div className="card">
                <div className="card-head"><div><h2>Son işlemler</h2></div><button className="text-link" onClick={() => go("/governance/audit")}>Tümü <ArrowRight /></button></div>
                <ul className="feed">
                  {audit.map((e) => <li key={e.id}><span><b className="mono">{e.actor}</b> · {e.action}<br /><span className="muted">{e.target}</span></span><span className="muted">{ago(e.ts)}</span></li>)}
                </ul>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  )
}

// ---------------------------------------------------------------- servis ekibi (geliştirici / sahip)

type Step = { title: string; text: string; done: boolean; action?: ReactNode }

function onboarding(srv: Server | undefined, pendingFor: (s: string) => boolean, act: {
  register: () => void; scan: () => void; tools: () => void; approvals: () => void; enableServer: () => void
}): Step[] {
  const enabledTools = srv?.tools.filter((t) => t.enabled).length ?? 0
  return [
    { title: "Sunucuyu kaydet", text: srv ? `${srv.name} kayıtlı (${srv.source})` : "REST servisini ya da MCP sunucunu gateway'e kaydet.",
      done: !!srv, action: <button className="primary small" onClick={act.register}><Plus />Kaydet</button> },
    { title: "Araçlar keşfedildi", text: srv?.tools.length ? `${srv.tools.length} araç bulundu, hepsi kapalı başladı` : "AutoCrawler en geç 30 sn içinde tarar.",
      done: !!srv?.tools.length, action: <button className="outline small" onClick={act.scan}><Radar />Şimdi tara</button> },
    { title: "Araçları taslakta aç",
      text: !enabledTools ? "Yayınlamak istediğin araçları ve sunucuyu aç."
        : srv?.enabled ? `${enabledTools} araç ve sunucu taslakta açık` : `${enabledTools} araç açık; sunucuyu da taslakta aç`,
      done: !!srv && (srv.enabled && enabledTools > 0 || srv.live),
      action: srv && enabledTools > 0 && !srv.enabled
        ? <button className="primary small" onClick={act.enableServer}>Sunucuyu taslakta aç</button>
        : <button className="outline small" onClick={act.tools}>Araçlara git</button> },
    { title: "Değişiklik talebi aç", text: "Çalışma kopyasındaki fark dondurulur ve ekibin sahibine gider.",
      done: !!srv && (srv.live || pendingFor(srv.name)), action: <button className="outline small" onClick={act.approvals}>Talep aç</button> },
    { title: "Servis sahibi onayı", text: srv?.live ? "Yayında: gateway yeni sürümü restart olmadan aldı." : "Ekipteki servis sahibi diff'i onaylar (kendi talebini kimse onaylayamaz).",
      done: !!srv?.live, action: <button className="outline small" onClick={act.approvals}>Onay merkezi</button> },
    { title: "Uygulama erişimi", text: srv?.agents.length ? `${srv.agents.join(", ")} erişebiliyor` : "Uygulama sahipleri talep eder, platform ekibi onaylar.",
      done: !!srv?.agents.length },
  ]
}

function TeamDashboard({ team }: { team: string }) {
  const { me, servers, tools, releases, teams, canApprove, run } = useStore()
  const calls = useCalls()
  const [register, setRegister] = useState(false)
  const t = teams.find((x) => x.key === team)
  const mine = servers.filter((s) => s.owner_team === team)
  const myTools = tools.filter((x) => x.owner_team === team)
  const pending = releases.filter((r) => r.status === "pending" && r.servers.some((s) => mine.some((m) => m.name === s)))
  const toApprove = pending.filter(canApprove)
  const focus = mine.find((s) => s.source === "manual" && !s.live) ?? mine.find((s) => s.source === "manual") ?? mine[0]
  const steps = onboarding(focus, (name) => pending.some((r) => r.servers.includes(name)), {
    register: () => setRegister(true), scan: () => run(() => api.scan(), "Scan now sinyali gönderildi"),
    tools: () => go(`/catalog/tools?q=${focus?.name ?? ""}`), approvals: () => go("/governance/approvals"),
    enableServer: () => focus && run(() => api.setServer(focus.name, true), `${focus.name} taslakta açıldı`),
  })
  const current = steps.findIndex((s) => !s.done)
  const teamCalls = useMemo(() => calls.filter((c) => mine.some((m) => m.name === c.server)), [calls, mine])
  const isOwner = !!me?.groups.includes("mcp-owner")

  return (
    <div className="view">
      <DashHead team={team} actions={<>
        <button className="outline" onClick={() => go("/catalog/builder")}><Hammer />Araç oluştur</button>
        {me?.can_register && <button className="primary" onClick={() => setRegister(true)}><Plus />Sunucu kaydet</button>}
      </>} />
      <section className="catalog" style={{ paddingTop: 24 }}>
        <div className="wrap stack">
          <div className="facts">
            <Fact label="Ekibimin sunucuları" value={mine.length} sub={`${mine.filter((s) => s.live).length} yayında`} accent />
            <Fact label="Yayında araç" value={myTools.filter((x) => x.status === "published").length} sub={`${myTools.length} araç`} />
            <Fact label="Taslak / onayda" value={`${myTools.filter((x) => x.status === "draft").length} / ${myTools.filter((x) => x.status === "pending").length}`} />
            <Fact label={isOwner ? "Onayını bekleyen" : "Açık talepler"} value={isOwner ? toApprove.length : pending.length} accent={isOwner && toApprove.length > 0} />
            <Fact label="Çağrı (son 500)" value={teamCalls.length} sub={`${teamCalls.filter((c) => c.outcome === "denied").length} reddedildi`} />
          </div>
          <div className="split wide-left">
            <div className="card">
              <div className="card-head">
                <div><h2>{focus ? `${focus.name} · yayına giden yol` : "İlk sunucunu gateway'e kaydet"}</h2>
                  <p>{t?.about}</p></div>
                {current === -1 ? <Badge kind="ok" icon={CircleCheck}>tamamlandı</Badge> : <Badge kind="info">adım {current + 1}/6</Badge>}
              </div>
              <ul className="checklist">
                {steps.map((s, i) => (
                  <li key={s.title} className={s.done ? "done" : i === current ? "current" : ""}>
                    <span className="ck">{s.done ? "✓" : i + 1}</span>
                    <span><strong>{s.title}</strong><small>{s.text}</small></span>
                    {i === current && s.action ? s.action : <span />}
                  </li>
                ))}
              </ul>
            </div>
            <div className="card">
              <div className="card-head"><div><h2>{isOwner ? "Onayını bekleyen talepler" : "Ekibin açık talepleri"}</h2><p>Kendi talebini onaylayamazsın</p></div>
                <ClipboardCheck /></div>
              {(isOwner ? toApprove : pending).length ? (
                <ul className="feed">
                  {(isOwner ? toApprove : pending).map((r) => (
                    <li key={r.id}>
                      <span><b>Talep #{r.id}</b> · {r.message || r.kind}<br /><span className="muted">{r.author} · {r.servers.join(", ")} · {r.changes} değişiklik</span></span>
                      <button className="outline small" onClick={() => go("/governance/approvals")}>{isOwner ? "İncele" : "Gör"}</button>
                    </li>
                  ))}
                </ul>
              ) : <p className="muted" style={{ margin: 0 }}>Bekleyen talep yok.</p>}
            </div>
          </div>
          <div className="section-head" style={{ marginBottom: 0 }}><div><h2 style={{ fontSize: 22 }}>Ekibimin sunucuları</h2></div></div>
          <div className="repo-grid">
            {mine.map((s) => <ServerCard key={s.name} s={s} onOpen={() => go(`/catalog/servers`)} />)}
            {!mine.length && <Empty title="Henüz sunucu yok" text="Sağ üstten “Sunucu kaydet” ile başla." icon={Plus} />}
          </div>
        </div>
      </section>
      <RegisterDialog open={register} onClose={() => setRegister(false)} />
    </div>
  )
}

// ---------------------------------------------------------------- uygulama sahibi

function AppOwnerDashboard() {
  const { me, apps, accessRequests } = useStore()
  const calls = useCalls()
  const mine = apps.filter((a) => me?.apps_owned.includes(a.name))
  const myCalls = calls.filter((c) => c.app && me?.apps_owned.includes(c.app))
  const top = useMemo(() => {
    const m = new Map<string, number>()
    for (const c of myCalls) m.set(`${c.server}.${c.tool}`, (m.get(`${c.server}.${c.tool}`) ?? 0) + 1)
    return [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, 6)
  }, [myCalls])
  const team = me?.teams[0] ?? ""
  return (
    <div className="view">
      <DashHead team={team} actions={<>
        <button className="outline" onClick={() => go("/catalog/tools")}>Araç kataloğu</button>
        <button className="primary" onClick={() => go("/runtime/playground")}>Agent'ı dene</button>
      </>} />
      <section className="catalog" style={{ paddingTop: 24 }}>
        <div className="wrap stack">
          <div className="facts">
            <Fact label="Uygulamalarım" value={mine.length} accent />
            <Fact label="İzinli araç" value={mine.reduce((n, a) => n + Object.values(a.grants).reduce((x, t) => x + t.length, 0), 0)} />
            <Fact label="Bekleyen talep" value={accessRequests.filter((r) => r.status === "pending" && me?.apps_owned.includes(r.app)).length} />
            <Fact label="Agent çağrısı" value={myCalls.length} sub={`${myCalls.filter((c) => c.outcome !== "ok").length} reddedildi/hata`} />
          </div>
          <div className="repo-grid">
            {mine.map((a) => (
              <article key={a.name} className="repo-card">
                <div className="repo-top"><span className="proto-icon"><Bot /></span>
                  <div><p className="repo-owner">app: {a.name}</p><h3 className="repo-title">{a.display_name}</h3></div></div>
                <p className="repo-description">{a.description}</p>
                <div className="repo-tags">{Object.entries(a.grants).map(([s, t]) => <span key={s} className="tag">{s}: {t.includes("*") ? "tümü" : t.join(", ")}</span>)}
                  {!Object.keys(a.grants).length && <span className="tag">henüz izin yok</span>}</div>
              </article>
            ))}
          </div>
          <div className="split">
            <RequestAccessForm />
            <div className="card">
              <div className="card-head"><div><h2>Agent'larımın en çok kullandığı araçlar</h2><p>Gateway audit kayıtlarından</p></div></div>
              {top.length ? <ul className="feed">{top.map(([k, n]) => <li key={k}><span className="mono">{k}</span><span>{n}</span></li>)}</ul>
                : <p className="muted" style={{ margin: 0 }}>Henüz çağrı yok. Playground'dan agent kimliğiyle deneyebilirsin.</p>}
            </div>
          </div>
          <AccessRequestsPanel only="mine" title="Erişim taleplerim" />
        </div>
      </section>
    </div>
  )
}
