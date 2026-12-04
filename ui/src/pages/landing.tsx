import {
  ArrowRight, Bot, Boxes, Building2, CircleCheck, ClipboardCheck, Compass, KeyRound, LogIn, Radar, ServerCog, ShieldCheck,
  Wrench,
} from "lucide-react"
import { useStore } from "@/store"
import { KIND, go } from "@/ui"

const STEPS = [
  [ServerCog, "Kaydet", "Servis ekibi REST, gRPC, Thrift ya da kendi MCP sunucusunu portaldan kaydeder."],
  [Radar, "Keşfet", "AutoCrawler IDL'den ve listTools'tan araçları çıkarır; hepsi kapalı başlar."],
  [ClipboardCheck, "Onayla", "Geliştirici talep açar, ekibin servis sahibi diff'i inceleyip yayınlar."],
  [KeyRound, "Erişim ver", "Uygulama sahibi talep eder, platform yöneticisi onaylar; varsayılan kapalı."],
  [Bot, "Kullan", "Agent'lar tek endpoint'ten keşfeder ve çağırır; DLP ve audit her çağrıda."],
] as const

export function Landing() {
  const { servers, tools, teams, apps } = useStore()
  const published = tools.filter((t) => t.status === "published").length
  const kinds = [...new Set(servers.map((s) => s.kind))]
  return (
    <div className="view">
      <section className="hero landing-hero">
        <div className="wrap hero-inner">
          <div>
            <p className="eyebrow">Akbank · Kurumsal MCP platformu</p>
            <h1 className="hero-title">Bankanın API'leri, <span>agent'lar için</span> güvenli araçlara dönüşsün</h1>
            <p className="hero-lead">
              MCP Gateway mevcut servisleri <strong>hiç değiştirmeden</strong> GenAI Studio, AkbankGPT ve diğer agent
              uygulamalarına açar: ekip bazlı sahiplik, dört göz onayı, uygulama bazlı erişim, kişisel veri maskeleme ve
              uçtan uca denetim tek bir katmanda.
            </p>
            <div className="btn-row" style={{ marginTop: 28 }}>
              <button className="primary" onClick={() => go("/login")}><LogIn />Giriş yap</button>
              <button className="outline" onClick={() => document.getElementById("how")?.scrollIntoView({ behavior: "smooth" })}>
                Nasıl çalışır <ArrowRight />
              </button>
            </div>
          </div>
          <div className="hero-cards" aria-hidden="true">
            <div className="hero-card"><ServerCog /><strong>{servers.length}</strong><small>SANAL SUNUCU</small></div>
            <div className="hero-card"><Wrench /><strong>{published}</strong><small>YAYINDA ARAÇ</small></div>
            <div className="hero-card"><Building2 /><strong>{teams.filter((t) => t.kind === "service").length}</strong><small>SERVİS EKİBİ</small></div>
            <div className="hero-card"><Bot /><strong>{apps.length}</strong><small>UYGULAMA</small></div>
          </div>
        </div>
      </section>

      <nav className="quick-links" aria-label="Desteklenen protokoller">
        <div className="wrap quick-links-track">
          {kinds.map((k) => {
            const K = KIND[k]
            return <span key={k} className="quick-link"><span className="quick-icon"><K.icon /></span><span>{K.label}<br /><small style={{ fontWeight: 400 }}>{K.wire}</small></span></span>
          })}
        </div>
      </nav>

      <section className="band" id="how">
        <div className="wrap">
          <div className="section-head"><div><h2>Nasıl çalışır</h2><p>Kayıttan çağrıya beş adım; her adımın sahibi belli.</p></div></div>
          <div className="steps">
            {STEPS.map(([Icon, title, text], i) => (
              <div className="step" key={title}>
                <span className="step-num">{String(i + 1).padStart(2, "0")}</span>
                <Icon style={{ color: "var(--brand)" }} />
                <h3>{title}</h3>
                <p>{text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="band subtle">
        <div className="wrap">
          <div className="section-head"><div><h2>Kim ne yapar?</h2><p>Girişte rolüne göre kendi panonu görürsün.</p></div></div>
          <div className="role-cards">
            <div className="role-card">
              <span className="feature-icon"><ShieldCheck /></span>
              <h3>Platform ekibi</h3>
              <p>AI Platform gateway'i işletir.</p>
              <ul><li>Erişim taleplerine karar verir</li><li>Uygulama kaydı ve izin matrisi</li><li>Acil kapatma, denetim, sağlık</li></ul>
            </div>
            <div className="role-card">
              <span className="feature-icon"><Boxes /></span>
              <h3>Servis ekipleri</h3>
              <p>Customer, Credit, Knowledge, Kart, Hazine…</p>
              <ul><li>Geliştirici: kayıt, keşif, araç düzenleme, talep</li><li>Servis sahibi: diff inceleme, onay, rollback</li><li>Kendi kendine onay yok</li></ul>
            </div>
            <div className="role-card">
              <span className="feature-icon"><Compass /></span>
              <h3>Uygulama ekipleri</h3>
              <p>GenAI Studio, AkbankGPT, Credit Agent.</p>
              <ul><li>Araç kataloğunda arar</li><li>Erişim talep eder, kullanımı izler</li><li>Agent'lar Omni MCP ya da aifx ile çağırır</li></ul>
            </div>
          </div>
        </div>
      </section>

      <section className="band">
        <div className="wrap">
          <div className="section-head"><div><h2>Platformdaki ekipler</h2><p>İki ekip servisini henüz kaydetmedi: demoda sen kaydedeceksin.</p></div></div>
          <div className="team-grid">
            {teams.filter((t) => t.kind !== "platform").map((t) => (
              <div className="card" key={t.key}>
                <div className="card-head">
                  <div><h3>{t.name}</h3><p>{t.about}</p></div>
                  {t.servers.length ? <span className="badge ok"><CircleCheck />{t.servers.length} sunucu</span>
                    : t.kind === "consumer" ? <span className="badge info">tüketici</span> : <span className="badge warn">kayıt bekliyor</span>}
                </div>
                <div className="repo-tags">{t.servers.map((s) => <span key={s} className="tag">{s}</span>)}</div>
              </div>
            ))}
          </div>
          <div className="cta-band" style={{ marginTop: 28 }}>
            <div><h2>Demoyu uçtan uca oyna</h2><p>Kart Platformu geliştiricisi olarak giriş yap, cards-service'i kaydet ve yayına kadar götür.</p></div>
            <button className="primary" onClick={() => go("/login")}><LogIn />Giriş yap</button>
          </div>
        </div>
      </section>
    </div>
  )
}
