import { useState } from "react"
import {
  ArrowDown, ArrowRight, Bot, Boxes, Cable, Compass, Database, FileCode2, Fingerprint, Globe, KeyRound, Network,
  Radar, Radio, ScrollText, Server, ShieldCheck, Terminal, Workflow, type LucideIcon,
} from "lucide-react"
import { useStore } from "@/store"
import { Badge } from "@/ui"

type Comp = { key: string; label: string; icon: LucideIcon; uber: string; what: string; files: string[] }

const COMPS: Comp[] = [
  { key: "registry", label: "MCP Registry", icon: Database, uber: "MCP Registry (control plane)",
    what: "Sunucu ve araç kataloğunun tek doğru kaynağı. Taslak → talep → onay → değişmez release. Sahiplik ve tier bilgisi burada.",
    files: ["mcpgw/registry/app.py", "mcpgw/registry/releases.py", "mcpgw/registry/diff.py"] },
  { key: "crawler", label: "AutoCrawler", icon: Radar, uber: "AutoCrawler (Cadence workflow)",
    what: "Cron + 'Scan now' sinyaliyle çalışan workflow: IDL registry'yi ve MCPFx heartbeat'ini tarar, LLM ile açıklama üretir, araçları kapalı yazar.",
    files: ["mcpgw/crawler/job.py", "mcpgw/crawler/cadence.py", "mcpgw/crawler/enrich.py"] },
  { key: "idl", label: "IDL registry", icon: FileCode2, uber: "IDL Registry (Protobuf / Thrift)",
    what: "Servis kataloğu: proto, Thrift ve OpenAPI tanımları. Crawler ve Muttley buradan okur.",
    files: ["idl/catalog.yaml", "idl/thrift/credit/credit.thrift", "idl/proto/trips/v1/trips.proto"] },
  { key: "access", label: "Access Control", icon: KeyRound, uber: "Access Control System (ABAC)",
    what: "Sunucu charter politikası + araç override'ı (ABAC) ve uygulama x araç grant'leri. Grant'ler her çağrıda canlı sorulur.",
    files: ["mcpgw/gateway/policy.py", "mcpgw/registry/access.py", "mcpgw/gateway/access.py"] },
  { key: "gateway", label: "Proxy Gateway", icon: Network, uber: "MCP Gateway data plane",
    what: "Config'ten sanal MCP sunucuları üretir (/<servis>/mcp). Snapshot'ı 2 sn'de bir ETag ile çeker, restart gerektirmez.",
    files: ["mcpgw/gateway/app.py", "mcpgw/gateway/protocol.py", "mcpgw/gateway/config_sync.py"] },
  { key: "omni", label: "Omni MCP", icon: Compass, uber: "Omni MCP (progressive discovery)",
    what: "Tek endpoint, 4 meta araç: discover_servers, discover_tools, get_tool_schema, invoke_tool. Keşif erişimle filtrelenir.",
    files: ["mcpgw/gateway/omni.py"] },
  { key: "muttley", label: "Muttley", icon: Cable, uber: "Muttley (service mesh sidecar)",
    what: "IDL-backed çağrılar (REST, gRPC, TChannel) Muttley'den geçer; hedef servis adından çözülür, backend'ler değişmez.",
    files: ["mcpgw/muttley/__main__.py"] },
  { key: "tchannel", label: "Thrift / TChannel", icon: Boxes, uber: "TChannel + Thrift handler",
    what: "JSON argümanlar IDL'e göre Thrift binary'ye kodlanır, TChannel çerçevesiyle gönderilir; cevap ve exception'lar JSON'a döner.",
    files: ["mcpgw/common/thrift.py", "mcpgw/gateway/handlers/tchannel.py", "mocks/credit_tchannel/server.py"] },
  { key: "mcpfx", label: "MCPFx", icon: Radio, uber: "MCPFx (native MCP framework)",
    what: "Ekiplerin native MCP sunucusu yazdığı çerçeve; heartbeat metriği yayar, kendini kaydettirmez.",
    files: ["mcpgw/mcpfx.py", "mocks/document_native/server.py", "mocks/logs_native/server.py"] },
  { key: "thirdparty", label: "3P MCP", icon: Globe, uber: "Third-party MCP service (Jira, Google)",
    what: "İç token dışarı çıkmaz: RFC 8693 token exchange ile yalnızca o 3P audience'ı için kısa ömürlü token alınır.",
    files: ["mcpgw/gateway/handlers/thirdparty.py", "mcpgw/idp/app.py"] },
  { key: "aifx", label: "aifx CLI", icon: Terminal, uber: "aifx · Code Mode",
    what: "Kodlama agent'ları MCP kurmadan kabuktan kullanır: aifx mcp list / search / call, çıktı dosyaya yazılır ve grep'lenir.",
    files: ["mcpgw/aifx.py"] },
  { key: "dlp", label: "DLP + projection", icon: ShieldCheck, uber: "PII redaction + Response Projection",
    what: "_fields ile cevap önce kırpılır, sonra TCKN, IBAN, kart, telefon, e-posta maskelenir. Kırpılan veri taranmaz bile.",
    files: ["mcpgw/gateway/projection.py", "mcpgw/gateway/redact.py"] },
]

const LAYERS: [string, string, string][] = [
  ["Kimlik", "JWT doğrulama: human / service / agent, app, on-behalf-of", "auth.py"],
  ["Yetki", "ABAC charter policy + uygulama grant'i (canlı, fail-closed)", "policy.py · access.py"],
  ["Koruma", "Rate limit (token bucket) + şema / zorunlu alan kontrolü", "ratelimit.py"],
  ["Handler", "http · grpc · tchannel → Muttley; native · 3P → MCP proxy", "handlers/"],
  ["Cevap", "Response projection (_fields) → DLP / PII maskeleme", "projection.py · redact.py"],
  ["Gözlem", "Prometheus metrik, OpenTelemetry trace (traceparent), audit", "telemetry.py"],
]

export function Architecture() {
  const { servers, tools, apps } = useStore()
  const [sel, setSel] = useState<Comp>(COMPS[0])
  const node = (k: string) => {
    const c = COMPS.find((x) => x.key === k)!
    return (
      <button key={k} className={`module-node ${sel.key === k ? "active" : ""}`} onClick={() => setSel(c)}>
        <c.icon />{c.label}
      </button>
    )
  }
  return (
    <div className="stack">
      <div className="split wide-left">
        <div className="diagram">
          <div className="module-map" style={{ gap: 10 }}>
            <div className="flow">
              {apps.map((a) => <b key={a.name}><Bot size={14} style={{ verticalAlign: -2 }} /> {a.display_name}</b>)}
              <b><Terminal size={14} style={{ verticalAlign: -2 }} /> Claude Code / aifx</b>
            </div>
            <ArrowDown className="muted" />
            <div className="flow">{node("omni")}<span className="muted mono" style={{ fontSize: 11 }}>ya da</span>
              <span className="module-node mono">/&lt;servis&gt;/mcp</span></div>
            <ArrowDown className="muted" />
            <div className="plane">
              <span className="plane-title">DATA PLANE · PROXY GATEWAY</span>
              <div className="flow">{node("gateway")}{node("access")}{node("dlp")}</div>
              <div className="layer-stack">
                {LAYERS.map(([t, d, f], i) => (
                  <div className="layer" key={t}><b>{i + 1}</b><span><strong>{t}</strong> · {d}</span><small>{f}</small></div>
                ))}
              </div>
            </div>
            <div className="flow">
              <span className="muted mono" style={{ fontSize: 11 }}>snapshot (ETag, 2 sn) ↑</span>
              <ArrowDown className="muted" />
            </div>
            <div className="split" style={{ width: "100%", maxWidth: 860 }}>
              <div className="plane ctrl">
                <span className="plane-title">CONTROL PLANE</span>
                <div className="flow" style={{ justifyContent: "center" }}>{node("registry")}{node("crawler")}{node("idl")}</div>
                <span className="muted" style={{ fontSize: 11 }}>taslak → talep → maker/checker → release</span>
              </div>
              <div className="plane">
                <span className="plane-title">MESH + BACKEND'LER</span>
                <div className="flow" style={{ justifyContent: "center" }}>{node("muttley")}{node("tchannel")}</div>
                <div className="flow" style={{ justifyContent: "center" }}>{node("mcpfx")}{node("thirdparty")}{node("aifx")}</div>
              </div>
            </div>
          </div>
        </div>
        <div className="card" style={{ position: "sticky", top: 110 }}>
          <span className="ai-badge"><sel.icon />{sel.uber}</span>
          <h2 style={{ marginTop: 14 }}>{sel.label}</h2>
          <p className="muted" style={{ fontSize: 13 }}>{sel.what}</p>
          <div className="group-label">Kod</div>
          <div className="stack" style={{ gap: 6 }}>{sel.files.map((f) => <code key={f} className="inline-code">{f}</code>)}</div>
          <div className="group-label" style={{ marginTop: 16 }}>Canlı</div>
          <div className="repo-tags">
            <span className="tag">{servers.length} sunucu</span>
            <span className="tag">{tools.filter((t) => t.status === "published").length} yayında araç</span>
            <span className="tag">{apps.length} uygulama</span>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-head"><div><h2>Uber ↔ POC eşlemesi</h2><p>Uber'in iç sistemleri yerine yerel mock'lar; davranış aynı</p></div></div>
        <div className="table-wrap">
          <table className="grid">
            <thead><tr><th>Uber</th><th>Bu POC</th><th>Mock kapsamı</th></tr></thead>
            <tbody>
              {([
                ["MCP Registry + Gateway Dashboard", "Registry (FastAPI + SQLite) + bu portal", "Tam: kayıt, tier, sahiplik, diff, onay, rollback"],
                ["Proxy Gateway, virtual MCP servers", "mcpgw.gateway, /<servis>/mcp", "Tam: stateless Streamable HTTP, sıcak yeniden yükleme"],
                ["AutoCrawler (Cadence)", "mcpgw.crawler + cadence.py", "Workflow/activity olay geçmişi, retry, cron + sinyal; kalıcı Cadence yok"],
                ["IDL Registry (Protobuf, Thrift)", "idl/ + catalog.yaml", "Proto (protoc), Thrift (kendi ayrıştırıcı), OpenAPI"],
                ["Muttley", "mcpgw.muttley", "HTTP, gRPC (ham bayt) ve TChannel yönlendirme; mTLS / politika yok"],
                ["TChannel + Thrift", "mcpgw.common.thrift", "Thrift binary + TChannel çerçeve (init, call req/res, error); fragmentation yok"],
                ["MCPFx + heartbeat metric", "mcpgw.mcpfx", "Heartbeat metriği + /metrics; metrik deposu = registry ingest"],
                ["Access Control System (ABAC)", "policy.py + uygulama grant'leri", "Charter + tool override, app grant, fail-closed kontrol"],
                ["Omni MCP", "/omni/mcp", "4 araç, erişime göre filtreli, sorgu skorlaması"],
                ["Response Projection", "_fields", "Nested path, liste ([]) desteği, bayt kazancı _meta'da"],
                ["aifx Code Mode", "python -m mcpgw.aifx", "mcp list / search / schema / call, --fields, --out"],
                ["Third-party MCP (Jira, Google)", "issues (mock Jira) + RFC 8693", "Token exchange, act zinciri"],
              ] as const).map(([u, p, m]) => <tr key={u}><td style={{ fontWeight: 600 }}>{u}</td><td className="mono" style={{ fontSize: 12 }}>{p}</td><td className="muted">{m}</td></tr>)}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-head"><div><h2>Yaşam döngüsü</h2><p>"Discovery doesn't imply exposure": keşfedilen her şey kapalı başlar</p></div></div>
        <div className="flow">
          {["Keşfedildi (kapalı)", "Taslak (maker)", "Talep (diff dondurulur)", "Onay (checker, dört göz)", "Yayında (release #n)", "Grant (uygulama)", "Çağrı"].map((s, i, a) => (
            <span key={s} style={{ display: "contents" }}><b>{s}</b>{i < a.length - 1 && <ArrowRight />}</span>
          ))}
        </div>
        <div className="flow" style={{ marginTop: 12 }}>
          <Badge kind="info" icon={Workflow}>Rollback = yeni talep + onay</Badge>
          <Badge kind="brand" icon={ShieldCheck}>Acil kapatma = anında release</Badge>
          <Badge kind="muted" icon={Fingerprint}>Grant iptali = sonraki çağrıda ret</Badge>
          <Badge kind="muted" icon={ScrollText}>Her adım audit'e yazılır</Badge>
          <Badge kind="muted" icon={Server}>Gateway restart yok</Badge>
        </div>
      </div>
    </div>
  )
}
