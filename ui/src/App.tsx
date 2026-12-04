import { useEffect, useState, type ComponentType } from "react"
import {
  Activity, ArrowUpRight, Bell, BookOpen, ChevronDown, CircleHelp, ClipboardCheck, Compass, Hammer, KeyRound, LayoutDashboard,
  LayoutGrid, LogIn, LogOut, Network, PlayCircle, Radar, Repeat, ShieldCheck, Sparkles, Wrench, type LucideIcon,
} from "lucide-react"
import { useStore } from "@/store"
import { Avatar, Logo, PageHead, ROLE_LABEL, SectionTabs, Toast, go, useRoute } from "@/ui"
import { Dashboard } from "@/pages/dashboard"
import { Landing } from "@/pages/landing"
import { Login } from "@/pages/login"
import { ServerRegistry } from "@/pages/servers"
import { ToolCatalog } from "@/pages/tools"
import { AutoDiscovery } from "@/pages/discovery"
import { ToolBuilder } from "@/pages/builder"
import { ApprovalCenter } from "@/pages/approvals"
import { AccessManagement } from "@/pages/access"
import { AuditSecurity } from "@/pages/audit"
import { Playground } from "@/pages/playground"
import { OmniPage } from "@/pages/omni"
import { Observability } from "@/pages/observability"
import { Architecture } from "@/pages/architecture"
import { Guide } from "@/pages/guide"

type Page = { path: string; label: string; icon: LucideIcon; title: string; desc: string; component: ComponentType }
type Section = { key: string; label: string; pages: Page[] }

const SECTIONS: Section[] = [
  {
    key: "catalog", label: "Katalog", pages: [
      { path: "/catalog/servers", label: "Sunucu kaydı", icon: LayoutGrid, title: "Sunucu kaydı",
        desc: "Sanal MCP sunucuları: her biri /<servis>/mcp altında, ayrı deployment olmadan. Sahiplik servis ekibinde kalır.",
        component: ServerRegistry },
      { path: "/catalog/tools", label: "Araç kataloğu", icon: Wrench, title: "Araç kataloğu",
        desc: "Keşfedilen ve elle eklenen tüm araçlar, yaşam döngüsü durumuyla. Keşif, yayın demek değildir.",
        component: ToolCatalog },
      { path: "/catalog/discovery", label: "Otomatik keşif", icon: Radar, title: "Otomatik keşif",
        desc: "AutoCrawler bir Cadence workflow'u olarak IDL registry'yi ve MCPFx heartbeat metriğini tarar; bulunanlar kapalı başlar.",
        component: AutoDiscovery },
      { path: "/catalog/builder", label: "Araç oluşturucu", icon: Hammer, title: "Araç oluşturucu",
        desc: "Mevcut bir REST operasyonunu kod yazmadan MCP aracına çevir. Araç taslak olarak kaydedilir.",
        component: ToolBuilder },
    ],
  },
  {
    key: "governance", label: "Yönetişim", pages: [
      { path: "/governance/approvals", label: "Onay merkezi", icon: ClipboardCheck, title: "Onay merkezi",
        desc: "Maker değişiklik talebi açar, sahip ekipten başka bir kişi (checker) diff'i inceleyip onaylar. Rollback de bir taleptir.",
        component: ApprovalCenter },
      { path: "/governance/access", label: "Erişim yönetimi", icon: KeyRound, title: "Erişim yönetimi",
        desc: "Uygulama x araç izinleri. Varsayılan kapalı: yalnızca yayınlanmış ve açıkça izin verilmiş araçlar çalışır.",
        component: AccessManagement },
      { path: "/governance/audit", label: "Denetim & güvenlik", icon: ShieldCheck, title: "Denetim ve güvenlik",
        desc: "Kontrol düzlemindeki her işlem ve veri düzlemindeki her çağrı kayıt altında. Ham PII loglanmaz.",
        component: AuditSecurity },
    ],
  },
  {
    key: "runtime", label: "Çalışma zamanı", pages: [
      { path: "/runtime/playground", label: "Playground", icon: PlayCircle, title: "Playground",
        desc: "Seçtiğin kimlikle gateway'e gerçek MCP isteği gönder; her katmanın kararını ve trace'i gör.",
        component: Playground },
      { path: "/runtime/omni", label: "Omni MCP", icon: Compass, title: "Omni MCP",
        desc: "Tek endpoint, artımlı keşif: discover_servers → discover_tools → get_tool_schema → invoke_tool.",
        component: OmniPage },
      { path: "/runtime/observability", label: "Gözlemlenebilirlik", icon: Activity, title: "Gözlemlenebilirlik",
        desc: "Gateway'den geçen gerçek çağrılar: sonuç, gecikme, maskeleme ve Muttley üzerindeki trafik.",
        component: Observability },
    ],
  },
  {
    key: "architecture", label: "Mimari", pages: [
      { path: "/architecture", label: "Mimari", icon: Network, title: "Mimari",
        desc: "Uber MCP Gateway mimarisinin mock'lanmış birebir karşılığı: kontrol düzlemi, veri düzlemi ve mesh.",
        component: Architecture },
      { path: "/architecture/guide", label: "Kullanım kılavuzu", icon: BookOpen, title: "Kullanım kılavuzu",
        desc: "ASD-STE100 (Simplified Technical English) formatında prosedürler ve Türkçe özetleri.",
        component: Guide },
    ],
  },
]

const ALL_PAGES = SECTIONS.flatMap((s) => s.pages.map((p) => ({ ...p, section: s })))

function UtilityBar() {
  return (
    <div className="utility">
      <div className="wrap">
        <span className="utility-note"><Sparkles />Akbank MCP Gateway · Konsept tasarım · Yerel sandbox</span>
        <div className="utility-links">
          <a href="https://www.uber.com/us/en/blog/designing-mcp-gateway/" target="_blank" rel="noopener noreferrer">
            Uber referans mimarisi <ArrowUpRight />
          </a>
          <a href="https://modelcontextprotocol.io/specification/" target="_blank" rel="noopener noreferrer">
            MCP spesifikasyonu <ArrowUpRight />
          </a>
        </div>
      </div>
    </div>
  )
}

function UserMenu() {
  const { me, signOut } = useStore()
  const [open, setOpen] = useState(false)
  useEffect(() => {
    if (!open) return
    const close = () => setOpen(false)
    window.addEventListener("click", close)
    return () => window.removeEventListener("click", close)
  }, [open])
  if (!me) return null
  const team = me.teams.find((t) => me.team_names[t]) ?? me.teams[0] ?? (me.is_admin ? "ai-platform" : "")
  return (
    <div className="user-menu" onClick={(e) => e.stopPropagation()}>
      <button className="access-chip" onClick={() => setOpen(!open)} aria-expanded={open}>
        <Avatar name={me.name} team={team} size={28} />
        <span className="chip-text">{me.name}<small>{me.team_names[team] ?? ROLE_LABEL[me.role]}</small></span>
        <ChevronDown size={16} />
      </button>
      {open && (
        <div className="menu" role="menu">
          <div className="menu-head">
            <strong>{me.name}</strong>
            <small>{me.title} · {ROLE_LABEL[me.role] ?? me.role}</small>
            <div className="repo-tags" style={{ margin: "8px 0 0" }}>{me.groups.map((g) => <span key={g} className="tag">{g}</span>)}</div>
          </div>
          <a href="#/" onClick={() => setOpen(false)}><LayoutDashboard />Panom</a>
          <a href="#/login" onClick={() => setOpen(false)}><Repeat />Başka kullanıcıyla giriş</a>
          <button onClick={() => { signOut(); setOpen(false); go("/") }}><LogOut />Çıkış yap</button>
        </div>
      )}
    </div>
  )
}

function Header({ route }: { route: string }) {
  const { me, releases, canApprove, accessRequests } = useStore()
  const waiting = releases.filter(canApprove).length + (me?.is_admin ? accessRequests.filter((r) => r.status === "pending").length : 0)
  const active = route === "/" ? "overview" : ALL_PAGES.find((p) => route.startsWith(p.path))?.section.key
  return (
    <header className="site-header">
      <div className="wrap header-inner">
        <a className="brand" href="#/" aria-label="Akbank MCP Gateway ana sayfa">
          <Logo /><span className="brand-product">MCP Gateway</span>
        </a>
        {me && (
          <nav className="main-nav" aria-label="Ana gezinme">
            <a className={`nav-link ${active === "overview" ? "active" : ""}`} href="#/">Panom</a>
            {SECTIONS.map((s) => (
              <a key={s.key} className={`nav-link ${active === s.key ? "active" : ""}`} href={`#${s.pages[0].path}`}>{s.label}</a>
            ))}
          </nav>
        )}
        <div className="header-actions">
          {me ? (
            <>
              <button className="icon-button" title="Kararını bekleyen talepler" aria-label="Kararını bekleyen talepler"
                onClick={() => go(me.is_admin ? "/" : "/governance/approvals")}>
                <Bell />{waiting > 0 && <span className="count">{waiting}</span>}
              </button>
              <a className="icon-button" href="#/architecture/guide" title="Kullanım kılavuzu" aria-label="Kullanım kılavuzu"><CircleHelp /></a>
              <UserMenu />
            </>
          ) : (
            <button className="primary" onClick={() => go("/login")}><LogIn />Giriş yap</button>
          )}
        </div>
      </div>
    </header>
  )
}

function Footer() {
  return (
    <footer>
      <div className="wrap">
        <div className="footer-brand"><Logo small /><span className="footer-product">MCP Gateway</span></div>
        <div className="footer-right">
          <a href="#/architecture/guide">Kılavuz</a>
          <a href="#/architecture">Mimari</a>
          <span>2026 · MCP Gateway konsepti</span>
          <span className="preview-badge">TASARIM ÖNİZLEMESİ</span>
        </div>
      </div>
      <div className="wrap">
        <p className="footer-disclaimer">
          Bağımsız tasarım çalışmasıdır; resmî Akbank ürünü değildir. Akbank adı ve logosu ilgili marka sahibine aittir.
          Tüm müşteri verileri sentetiktir. Mimari, Uber Engineering'in "Designing MCP Gateway" yazısından uyarlanmıştır.
        </p>
      </div>
    </footer>
  )
}

export default function App() {
  const route = useRoute()
  const { offline, me, loading } = useStore()
  const path = route.split("?")[0]
  const page = ALL_PAGES.find((p) => p.path === path) ?? ALL_PAGES.find((p) => path.startsWith(p.path + "/"))

  // Oturum yoksa: "/" landing, diğer her şey giriş ekranı (geri dönüş adresiyle)
  useEffect(() => {
    if (!loading && !me && path !== "/" && path !== "/login") go(`/login?next=${encodeURIComponent(route)}`)
  }, [loading, me, path, route])

  if (path === "/login") return <><Login /><Toast /></>
  if (loading) return null

  return (
    <>
      <UtilityBar />
      <Header route={path} />
      {offline && <div className="offline">Registry'ye ulaşılamıyor; yeniden bağlanmaya çalışılıyor…</div>}
      <main id="main">
        {!me ? <Landing /> : !page ? <Dashboard /> : (
          <div className="view" key={page.path}>
            <PageHead title={page.title} desc={page.desc} eyebrow={page.section.label} />
            <section className="catalog">
              <div className="wrap">
                <SectionTabs active={page.path} items={page.section.pages.map((p) => ({ path: p.path, label: p.label, icon: p.icon }))} />
                <page.component />
              </div>
            </section>
          </div>
        )}
      </main>
      <Footer />
      <Toast />
    </>
  )
}
