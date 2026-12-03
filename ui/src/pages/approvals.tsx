import { useEffect, useState } from "react"
import { Check, ChevronDown, ChevronUp, History, RotateCcw, Send, X } from "lucide-react"
import { api, type Release } from "@/api"
import { useStore } from "@/store"
import { Badge, DiffView, Empty, ago, fmtTime } from "@/ui"

const KIND_LABEL: Record<string, string> = { change: "değişiklik", rollback: "rollback", initial: "ilk", emergency: "acil kapatma" }
const STATUS_KIND: Record<string, string> = { pending: "info", published: "ok", rejected: "brand", superseded: "muted" }
const STATUS_LABEL: Record<string, string> = { pending: "Onay bekliyor", published: "Yayınlandı", rejected: "Reddedildi", superseded: "Eskidi" }

export function ApprovalCenter() {
  const { releases, changes, servers, me, canManage, run } = useStore()
  const [msg, setMsg] = useState("")
  const pending = releases.filter((r) => r.status === "pending")
  const history = releases.filter((r) => r.status !== "pending")
  const live = releases.find((r) => r.status === "published")
  const draft = changes?.changes ?? []
  const canPropose = !!me && (changes?.servers ?? []).length > 0 &&
    (changes?.servers ?? []).every((s) => canManage(servers.find((x) => x.name === s)?.owner_team ?? ""))

  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <div>
            <h2>Çalışma kopyası → talep</h2>
            <p>Taslaktaki {draft.length} değişiklik, canlı release #{changes?.live_release ?? "—"} ile karşılaştırılır. Talep açılınca diff dondurulur.</p>
          </div>
          <div className="btn-row">
            <input className="input" style={{ width: 300 }} placeholder="Talep gerekçesi" value={msg} onChange={(e) => setMsg(e.target.value)} />
            <button className="primary" disabled={!canPropose}
              title={canPropose ? "" : draft.length ? "Etkilenen sunucuların sahip ekibinde olmalısın" : "Fark yok"}
              onClick={() => run(() => api.propose(msg || "değişiklik talebi"), "Talep açıldı; sahip ekipten başka bir kişinin onayı bekleniyor").then(() => setMsg(""))}>
              <Send />Talep aç
            </button>
          </div>
        </div>
        <DiffView diff={draft} limit={6} />
      </div>

      <div className="section-head" style={{ marginBottom: 0 }}>
        <div><h2 style={{ fontSize: 22 }}>Onay kuyruğu</h2><p>Kendi talebini kimse onaylayamaz; platform yöneticisi de sahip onayını atlayamaz.</p></div>
      </div>
      {pending.length ? pending.map((r) => <PendingCard key={r.id} r={r} />) : <Empty title="Bekleyen talep yok" icon={Check} />}

      <div className="card">
        <div className="card-head"><div><h2>Yayın geçmişi</h2><p>Canlı: #{live?.id ?? "—"} · her yayın değişmez bir snapshot'tır</p></div></div>
        <div className="table-wrap">
          <table className="grid">
            <thead><tr><th>#</th><th>Tür</th><th>Durum</th><th>Sunucular</th><th>Yazar → onay</th><th>Not</th><th>Zaman</th><th /></tr></thead>
            <tbody>
              {history.map((r) => <HistoryRow key={r.id} r={r} live={live?.id === r.id} />)}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

function PendingCard({ r }: { r: Release }) {
  const { me, canApprove, run } = useStore()
  const [full, setFull] = useState<Release | null>(null)
  const [reason, setReason] = useState("")
  useEffect(() => { api.release(r.id).then(setFull).catch(() => {}) }, [r.id])
  const can = canApprove(r)
  const why = !me ? "Kimlik seç" : me.sub === r.author ? "Dört göz: kendi talebini onaylayamazsın"
    : !me.groups.includes("mcp-owner") ? "mcp-owner rolü gerekir" : !can ? "Sahip ekipte değilsin" : ""
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <div className="btn-row"><h2>Talep #{r.id}</h2><Badge kind="info">{KIND_LABEL[r.kind]}</Badge>{r.servers.map((s) => <span key={s} className="tag">{s}</span>)}</div>
          <p>{r.message || "—"} · <b>{r.author}</b> · {ago(r.created_at)} · taban #{r.base_release_id}{r.rollback_of ? ` · hedef #${r.rollback_of}` : ""}</p>
        </div>
        <div className="btn-row">
          <input className="input" style={{ width: 220 }} placeholder="Ret gerekçesi" value={reason} onChange={(e) => setReason(e.target.value)} />
          <button className="outline" disabled={!can && !(me && me.groups.includes("mcp-owner"))} title={why}
            onClick={() => run(() => api.reject(r.id, reason), `Talep #${r.id} reddedildi`)}><X />Reddet</button>
          <button className="primary" disabled={!can} title={why}
            onClick={() => run(() => api.approve(r.id), `Talep #${r.id} yayınlandı; gateway restart olmadan alacak`)}><Check />Onayla ve yayınla</button>
        </div>
      </div>
      {why && <p className="hint" style={{ marginTop: -6 }}>{why}</p>}
      {full?.diff ? <DiffView diff={full.diff} /> : <p className="muted">Diff yükleniyor…</p>}
    </div>
  )
}

function HistoryRow({ r, live }: { r: Release; live: boolean }) {
  const { me, canDecide, ownerOf, run } = useStore()
  const [open, setOpen] = useState(false)
  const [full, setFull] = useState<Release | null>(null)
  const canRollback = r.status === "published" && !live && !!me && r.servers.length > 0 && r.servers.every((s) => canDecide(ownerOf(s)))
  return (
    <>
      <tr>
        <td className="mono">#{r.id}{live && <> <Badge kind="ok">canlı</Badge></>}</td>
        <td>{KIND_LABEL[r.kind] ?? r.kind}</td>
        <td><Badge kind={STATUS_KIND[r.status]}>{STATUS_LABEL[r.status]}</Badge></td>
        <td>{r.servers.map((s) => <span key={s} className="tag" style={{ marginRight: 4 }}>{s}</span>)}</td>
        <td className="muted">{r.author} → {r.approver ?? "—"}</td>
        <td className="muted" style={{ maxWidth: 260 }}>{r.message}</td>
        <td className="muted">{fmtTime(r.decided_at ?? r.created_at)}</td>
        <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
          <div className="btn-row" style={{ justifyContent: "flex-end" }}>
            <button className="outline small" onClick={async () => { setOpen(!open); if (!full) setFull(await api.release(r.id)) }}>
              {open ? <ChevronUp /> : <ChevronDown />}Diff
            </button>
            {r.status === "published" && !live && (
              <button className="outline small" disabled={!canRollback} title={canRollback ? "" : "Sahip ekipte mcp-owner rolü gerekir"}
                onClick={() => run(() => api.rollback(r.id, `rollback to #${r.id}`), `#${r.id}'e dönüş talebi açıldı; başka bir sahip onaylamalı`)}>
                <RotateCcw />Buna dön
              </button>
            )}
          </div>
        </td>
      </tr>
      {open && (
        <tr><td colSpan={8} style={{ background: "var(--subtle)" }}>
          {full?.diff ? <DiffView diff={full.diff} limit={20} /> : <span className="muted"><History size={14} /> yükleniyor…</span>}
        </td></tr>
      )}
    </>
  )
}
