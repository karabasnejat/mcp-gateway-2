import type { ComponentType } from "react"
import {
  Activity, ArrowUpRight, Bell, BookOpen, Bot, CircleHelp, ClipboardCheck, Compass, Hammer, KeyRound, LayoutGrid,
  Network, PlayCircle, Radar, ShieldCheck, Sparkles, UserRound, Wrench, type LucideIcon,
} from "lucide-react"
import { useStore } from "@/store"
import { Dialog, Logo, PageHead, ROLE_LABEL, SectionTabs, Toast, go, initials, useRoute } from "@/ui"
import { Overview } from "@/pages/overview"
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

function Header({ route }: { route: string }) {
  const { me, persona, releases, canApprove, setPersonaOpen } = useStore()
  const waiting = releases.filter(canApprove).length
  const active = route === "/" ? "overview" : ALL_PAGES.find((p) => route.startsWith(p.path))?.section.key
  return (
    <header className="site-header">
      <div className="wrap header-inner">
        <a className="brand" href="#/" aria-label="Akbank MCP Gateway ana sayfa">
          <Logo /><span className="brand-product">MCP Gateway</span>
        </a>
        <nav className="main-nav" aria-label="Ana gezinme">
          <a className={`nav-link ${active === "overview" ? "active" : ""}`} href="#/">Genel bakış</a>
          {SECTIONS.map((s) => (
            <a key={s.key} className={`nav-link ${active === s.key ? "active" : ""}`} href={`#${s.pages[0].path}`}>{s.label}</a>
          ))}
        </nav>
        <div className="header-actions">
          <button className="icon-button" title="Onayını bekleyen talepler" aria-label="Onayını bekleyen talepler"
            onClick={() => go("/governance/approvals")}>
            <Bell />{waiting > 0 && <span className="count">{waiting}</span>}
          </button>
          <button className={`access-chip ${me ? "" : "none"}`} onClick={() => setPersonaOpen(true)}>
            {me ? (
              <>
                <span className="avatar-dot">{initials(persona?.label ?? me.sub)}</span>
                <span className="chip-text">{persona?.label ?? me.sub}<small>{ROLE_LABEL[me.role] ?? me.role}</small></span>
                <span className="dot" />
              </>
            ) : (<><UserRound />Kimlik seç</>)}
          </button>
          <a className="icon-button" href="#/architecture/guide" title="Kullanım kılavuzu" aria-label="Kullanım kılavuzu"><CircleHelp /></a>
        </div>
      </div>
    </header>
  )
}

function PersonaDialog() {
  const { personas, persona, me, personaOpen, setPersonaOpen, switchPersona, signOut, notify } = useStore()
  const groups: [string, (r: string) => boolean][] = [
    ["Akbank · ekipler", (r) => ["developer", "owner", "admin"].includes(r)],
    ["Akbank · uygulama agent'ları", (r) => r === "agent"],
  ]
  const akbank = personas.filter((p) => !["alice", "maya", "omer"].includes(p.key))
  const uber = personas.filter((p) => ["alice", "maya", "omer"].includes(p.key))
  const item = (p: typeof personas[number]) => (
    <button key={p.key} className={`persona ${persona?.key === p.key ? "active" : ""}`}
      onClick={async () => {
        try { await switchPersona(p.key); setPersonaOpen(false) } catch (e) { notify(String(e), "error") }
      }}>
      <span className="avatar-dot">{p.actor_type === "agent" ? <Bot size={16} /> : initials(p.label)}</span>
      <span><strong>{p.label}</strong> <span className="tag">{p.key}</span><small>{p.note}</small></span>
      <span className="tag">{p.app ? `app: ${p.app}` : p.team}</span>
    </button>
  )
  return (
    <Dialog open={personaOpen} onClose={() => setPersonaOpen(false)} title="Kimlik seç"
      subtitle="Geliştirme kimlikleri · mock IdP · yetkiyi backend token'dan belirler">
      <div className="persona-list">
        {groups.map(([label, f]) => (
          <div key={label} className="stack" style={{ gap: 8 }}>
            <div className="group-label">{label}</div>
            {akbank.filter((p) => f(p.role)).map(item)}
          </div>
        ))}
        <div className="group-label">Uber referans senaryosu</div>
        {uber.map(item)}
      </div>
      <div className="dialog-actions">
        {me && <button className="outline" onClick={() => { signOut(); setPersonaOpen(false) }}>Çıkış (salt okunur)</button>}
        <button className="primary" onClick={() => setPersonaOpen(false)}>Kapat</button>
      </div>
    </Dialog>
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
  const { offline } = useStore()
  const path = route.split("?")[0]
  const page = ALL_PAGES.find((p) => p.path === path) ?? ALL_PAGES.find((p) => path.startsWith(p.path + "/"))
  return (
    <>
      <UtilityBar />
      <Header route={route} />
      {offline && <div className="offline">Registry'ye ulaşılamıyor; yeniden bağlanmaya çalışılıyor…</div>}
      <main id="main">
        {!page ? <Overview /> : (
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
      <PersonaDialog />
      <Toast />
    </>
  )
}
