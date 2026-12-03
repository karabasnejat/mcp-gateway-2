import { useState } from "react"
import {
  ArrowRight, Boxes, CircleCheck, CircleX, ClipboardCheck, Compass, Hammer, KeyRound, PlayCircle, Radar, Search,
  ServerCog, ShieldCheck, Wrench,
} from "lucide-react"
import { api } from "@/api"
import { useStore } from "@/store"
import { DiffView, Fact, go } from "@/ui"

const DEMO = [
  ["Keşif", "AutoCrawler (Cadence) IDL'leri ve MCPFx heartbeat'lerini tarar; araçlar kapalı gelir.", "/catalog/discovery"],
  ["Taslak", "customer.dev aracı açar, açıklamayı ya da şemayı JSON editöründe düzenler.", "/catalog/tools"],
  ["Talep", "Maker, çalışma kopyasındaki farkı değişiklik talebi olarak dondurur.", "/governance/approvals"],
  ["Onay", "customer.owner diff'i inceler; kendi talebini kimse onaylayamaz.", "/governance/approvals"],
  ["Yayın", "Gateway yeni release'i 2 sn içinde restart olmadan alır.", "/"],
  ["Erişim", "platform.admin uygulamaya araç izni verir; varsayılan kapalı.", "/governance/access"],
  ["Çağrı", "GenAI Studio agent'ı aracı çağırır: Muttley, DLP, audit.", "/runtime/playground"],
  ["Geri alma", "İzin geri alınır, sonraki çağrı reddedilir; rollback talebi onaylanır.", "/governance/audit"],
] as const

export function Overview() {
  const { servers, tools, releases, changes, health, me, canManage, run } = useStore()
  const [q, setQ] = useState("")
  const [msg, setMsg] = useState("")
  const published = tools.filter((t) => t.status === "published").length
  const pending = releases.filter((r) => r.status === "pending")
  const live = releases.find((r) => r.status === "published")
  const pendingDiff = changes?.changes ?? []
  const canPropose = !!me && (changes?.servers ?? []).length > 0 &&
    (changes?.servers ?? []).every((s) => canManage(servers.find((x) => x.name === s)?.owner_team ?? ""))
  const kinds = new Set(servers.map((s) => s.kind))

  return (
    <div className="view">
      <section className="hero">
        <div className="wrap hero-inner">
          <div>
            <p className="eyebrow">Kurumsal MCP platformu</p>
            <h1 className="hero-title">Mevcut API'leri <span>güvenle</span> agent aracına dönüştür</h1>
            <p className="hero-lead">
              REST, gRPC, <strong>Thrift/TChannel</strong> ve native MCP servislerini <strong>hiç değiştirmeden</strong> tek bir
              yönetişim katmanının arkasında sunar: otomatik keşif, maker/checker onayı, uygulama bazlı erişim, DLP ve
              uçtan uca denetim. Mimari, Uber'in MCP Gateway tasarımının birebir mock'udur.
            </p>
            <form className="search" onSubmit={(e) => { e.preventDefault(); go(`/catalog/tools?q=${encodeURIComponent(q)}`) }}>
              <Search />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Araç ara: kredi geçmişi, müşteri profili, doküman…" />
              <button className="primary" type="submit">Ara</button>
            </form>
            <div className="popular">
              Sık kullanılanlar:
              {["get_credit_history", "get_customer_profile", "search_documents"].map((x) => (
                <button key={x} onClick={() => go(`/catalog/tools?q=${x}`)}>{x}</button>
              ))}
            </div>
          </div>
          <div className="hero-cards" aria-hidden="true">
            <div className="hero-card"><ServerCog /><strong>{servers.length}</strong><small>SANAL SUNUCU</small></div>
            <div className="hero-card"><Wrench /><strong>{published}</strong><small>YAYINDA ARAÇ</small></div>
            <div className="hero-card"><Boxes /><strong>{kinds.size}</strong><small>PROTOKOL</small></div>
            <div className="hero-card"><ClipboardCheck /><strong>{pending.length}</strong><small>ONAY BEKLEYEN</small></div>
          </div>
        </div>
      </section>

      <nav className="quick-links" aria-label="Hızlı bağlantılar">
        <div className="wrap quick-links-track">
          {([
            [ServerCog, "Sunucu kaydet", "/catalog/servers"], [Radar, "Keşfi çalıştır", "/catalog/discovery"],
            [Hammer, "Araç oluştur", "/catalog/builder"], [ClipboardCheck, "Onay merkezi", "/governance/approvals"],
            [KeyRound, "Erişim yönetimi", "/governance/access"], [PlayCircle, "Playground", "/runtime/playground"],
            [Compass, "Omni MCP", "/runtime/omni"],
          ] as const).map(([Icon, label, path]) => (
            <button key={path} className="quick-link" onClick={() => go(path)}>
              <span className="quick-icon"><Icon /></span><span>{label}</span>
            </button>
          ))}
        </div>
      </nav>

      <section className="band">
        <div className="wrap">
          <div className="section-head">
            <div><h2>Platform durumu</h2><p>Registry'den ve gateway'den canlı okunur; 4 sn'de bir yenilenir.</p></div>
          </div>
          <div className="facts">
            <Fact label="Canlı release" value={`#${live?.id ?? "—"}`} sub={live ? `${live.kind} · ${live.approver ?? "—"} onayladı` : ""} accent />
            <Fact label="Sanal sunucu" value={servers.filter((s) => s.live).length} sub={`${servers.length} kayıtlı`} />
            <Fact label="Yayında araç" value={published} sub={`${tools.length} keşfedilmiş`} />
            <Fact label="Onay bekleyen" value={pending.length} sub="değişiklik talebi" />
            <Fact label="Taslak fark" value={pendingDiff.length} sub="çalışma kopyası ≠ canlı" />
            <Fact label="Grant sürümü" value={`v${health?.grants_version ?? "—"}`} sub="uygulama x araç" />
          </div>
          <div className="split" style={{ marginTop: 20 }}>
            <div className="card">
              <div className="card-head"><div><h2>Bileşen sağlığı</h2><p>Kontrol düzlemi, veri düzlemi ve mesh</p></div></div>
              <div className="table-wrap">
                <table className="grid">
                  <tbody>
                    {(health?.components ?? []).map((c) => (
                      <tr key={c.key}>
                        <td>{c.name}</td>
                        <td className="muted">{c.detail ?? ""}</td>
                        <td style={{ textAlign: "right" }}>
                          {c.ok ? <span className="status ok"><CircleCheck />Sağlıklı</span> : <span className="status denied"><CircleX />Sorunlu</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            <div className="card">
              <div className="card-head"><div><h2>Config dağıtımı</h2><p>Gateway yalnızca onaylanmış snapshot'ı çeker (ETag, 2 sn)</p></div></div>
              <div className="facts" style={{ gridTemplateColumns: "1fr 1fr" }}>
                <Fact label="Registry canlı" value={`#${health?.live_release ?? "—"}`} />
                <Fact label="Grant tablosu" value={`v${health?.grants_version ?? "—"}`} />
              </div>
              <div className="table-wrap" style={{ marginTop: 12 }}>
                <table className="grid">
                  <thead><tr><th>Replica</th><th>Config</th><th>Grant</th><th /></tr></thead>
                  <tbody>
                    {(health?.gateways ?? []).map((g) => (
                      <tr key={g.name}>
                        <td className="mono">{g.name}</td>
                        <td>#{g.config_version ?? "—"}</td>
                        <td>v{g.access_version ?? "—"}</td>
                        <td style={{ textAlign: "right" }}>
                          {g.in_sync ? <span className="badge ok"><CircleCheck />Senkron</span> : <span className="badge warn">Senkronlanıyor</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="band subtle">
        <div className="wrap">
          <div className="section-head">
            <div><h2>Uçtan uca demo akışı</h2><p>Keşiften onaya, çağrıdan yetki iptaline ve geri almaya kadar izlenebilir yol.</p></div>
            <button className="text-link" onClick={() => go("/architecture/guide")}>Kılavuzu aç <ArrowRight /></button>
          </div>
          <div className="steps">
            {DEMO.map(([title, text, path], i) => (
              <div className="step" key={title}>
                <span className="step-num">{String(i + 1).padStart(2, "0")}</span>
                <h3>{title}</h3>
                <p>{text}</p>
                <button className="wiki-link" onClick={() => go(path)}>Git <ArrowRight /></button>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="band">
        <div className="wrap">
          <div className="section-head">
            <div>
              <h2>Yayınlanmamış değişiklikler</h2>
              <p>Çalışma kopyası ile canlı release #{changes?.live_release ?? "—"} arasındaki fark. Talep açılmadan canlıya çıkmaz.</p>
            </div>
            {pendingDiff.length > 0 && (
              <div className="btn-row">
                <input className="input" style={{ width: 280 }} placeholder="Talep notu (ör. açıklama iyileştirmesi)" value={msg}
                  onChange={(e) => setMsg(e.target.value)} />
                <button className="primary" disabled={!canPropose}
                  title={canPropose ? "" : "Etkilenen sunucuların sahip ekibinde olmalısın"}
                  onClick={() => run(() => api.propose(msg || "değişiklik talebi"), "Değişiklik talebi açıldı").then(() => setMsg(""))}>
                  <ShieldCheck />Talep aç
                </button>
              </div>
            )}
          </div>
          <DiffView diff={pendingDiff} limit={8} />
        </div>
      </section>
    </div>
  )
}
