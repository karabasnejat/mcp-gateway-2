import { useState } from "react"
import { ArrowLeft, Building2, KeyRound, LogIn, ShieldCheck, Workflow } from "lucide-react"
import { useStore } from "@/store"
import { Avatar, Logo, ROLE_LABEL, go, queryParam } from "@/ui"

const TEAM_ORDER = ["ai-platform", "customer-team", "credit-team", "knowledge-team", "cards-team", "treasury-team",
  "genai-studio-team"]
const TEAM_NOTE: Record<string, string> = {
  "cards-team": "Servisini henüz kaydetmedi",
  "treasury-team": "MCP sunucusunu henüz kaydetmedi",
  "genai-studio-team": "Tüketici ekip · uygulama sahibi",
  "ai-platform": "Gateway'i işletir",
}

export function Login() {
  const { personas, teams, switchPersona, notify } = useStore()
  const [username, setUsername] = useState("")
  const [busy, setBusy] = useState("")
  const humans = personas.filter((p) => p.actor_type === "human")
  const teamName = (k: string) => teams.find((t) => t.key === k)?.name ?? k
  const login = async (key: string) => {
    setBusy(key)
    try {
      await switchPersona(key)
      go(queryParam("next") || "/")
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error")
    } finally {
      setBusy("")
    }
  }
  const groups = TEAM_ORDER.map((t) => [t, humans.filter((p) => p.team === t)] as const).filter(([, ps]) => ps.length)
  const uber = humans.filter((p) => !TEAM_ORDER.includes(p.team))

  return (
    <div className="login-shell view">
      <aside className="login-aside">
        <div className="logo-chip"><Logo small /><span>MCP Gateway</span></div>
        <div>
          <h1>Kurumsal MCP platformuna giriş</h1>
          <p>Servis ekipleri API'lerini agent aracına dönüştürür, sahip ekip onaylar, platform ekibi kimin neye erişeceğine karar verir.</p>
          <ul className="login-points">
            <li><Building2 />Her ekip kendi servisini kaydeder; sahiplik ekipte kalır.</li>
            <li><Workflow />Keşfedilen her araç kapalı başlar; yayın dört göz onayıyla.</li>
            <li><KeyRound />Uygulamalar yalnızca açıkça izin verilen araçları çağırabilir.</li>
            <li><ShieldCheck />TCKN, IBAN, kart ve iletişim bilgileri gateway'de maskelenir.</li>
          </ul>
        </div>
        <small>DEMO ORTAMI · Kurumsal SSO yerine mock kimlik sağlayıcı · Kişi adları kurgusaldır</small>
      </aside>
      <main className="login-main">
        <button className="text-link" onClick={() => go("/")}><ArrowLeft />Ana sayfa</button>
        <div>
          <p className="eyebrow">Oturum aç</p>
          <h2>Hoş geldin</h2>
          <p className="muted" style={{ margin: "6px 0 0" }}>Kurumsal hesabınla devam et ya da demo kullanıcılarından birini seç.</p>
        </div>
        <div className="login-card">
          <form onSubmit={(e) => {
            e.preventDefault()
            const p = humans.find((x) => x.key === username.trim().toLowerCase() || x.sub === username.trim().toLowerCase())
            if (p) login(p.key)
            else notify("Bu kullanıcı adı demo dizininde yok (ör. cards.dev, platform.admin)", "error")
          }}>
            <label className="field-label" htmlFor="u">Kurumsal kullanıcı adı</label>
            <div className="input-group">
              <input id="u" className="input" placeholder="ör. cards.dev" value={username} onChange={(e) => setUsername(e.target.value)}
                autoComplete="username" />
              <button className="primary" type="submit"><LogIn />Akbank SSO ile devam et</button>
            </div>
            <p className="hint">Demo ortamında parola yoktur; mock kimlik sağlayıcı seçilen kullanıcıya imzalı bir JWT verir.</p>
          </form>
          <div className="divider">YA DA DEMO KULLANICISI SEÇ</div>
          <div className="stack" style={{ gap: 18 }}>
            {groups.map(([team, ps]) => (
              <div className="team-block" key={team}>
                <div className="team-block-head"><h3>{teamName(team)}</h3><span>{TEAM_NOTE[team] ?? ""}</span></div>
                <div className="user-grid">
                  {ps.map((p) => (
                    <button key={p.key} className="user-tile" disabled={!!busy} onClick={() => login(p.key)}>
                      <Avatar name={p.name} team={p.team} />
                      <span>
                        <strong>{p.name}</strong>
                        <small>{p.title}{(ROLE_LABEL[p.role] ?? p.role).toLowerCase() !== p.title.toLowerCase() ? ` · ${ROLE_LABEL[p.role] ?? p.role}` : ""}</small>
                        <span className="tag">{p.key}</span>
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            ))}
            {uber.length > 0 && (
              <details>
                <summary className="muted" style={{ cursor: "pointer", fontSize: 12 }}>Uber referans senaryosu kullanıcıları</summary>
                <div className="user-grid" style={{ marginTop: 10 }}>
                  {uber.map((p) => (
                    <button key={p.key} className="user-tile" onClick={() => login(p.key)}>
                      <Avatar name={p.name} team={p.team} />
                      <span><strong>{p.name}</strong><small>{p.title} · {p.team}</small></span>
                    </button>
                  ))}
                </div>
              </details>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}
