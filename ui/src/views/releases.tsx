import { useEffect, useState } from "react"
import { ArrowRight, ChevronDown, RotateCcw } from "lucide-react"
import { api, type Release } from "@/api"
import { DiffView } from "@/components/diff-view"
import { Badge, Button, Card, CardHeader, Empty, Panel } from "@/components/kit"
import { run } from "@/views/run"
import type { Store } from "@/store"
import { cn } from "@/lib/utils"

const STATUS: Record<Release["status"], { text: string; tone: "success" | "warning" | "muted" }> = {
  published: { text: "yayında", tone: "success" },
  pending: { text: "onay bekliyor", tone: "warning" },
  rejected: { text: "reddedildi", tone: "muted" },
  superseded: { text: "eskidi", tone: "muted" },
}

function ago(iso: string | null): string {
  if (!iso) return ""
  const s = (Date.now() - new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z").getTime()) / 1000
  if (s < 60) return "az önce"
  if (s < 3600) return `${Math.floor(s / 60)} dk önce`
  if (s < 86400) return `${Math.floor(s / 3600)} sa önce`
  return `${Math.floor(s / 86400)} gün önce`
}

function ReleaseRow({ r, liveId, store }: { r: Release; liveId: number; store: Store }) {
  const [open, setOpen] = useState(r.status === "pending")
  const [diff, setDiff] = useState<Release["diff"]>()
  const st = STATUS[r.status]
  const isLive = r.id === liveId
  const own = store.me?.sub === r.author
  const canAct = r.status === "pending" && store.canApprove(r)
  const canManageAll = r.servers.every((n) => store.canManage(store.servers.find((s) => s.name === n)?.owner_team ?? ""))
  useEffect(() => {
    if (open && !diff) api.release(r.id).then((x) => setDiff(x.diff))
  }, [open, diff, r.id])
  const toggle = () => setOpen((v) => !v)

  return (
    <div className={cn("rounded-2xl border border-border bg-card", r.status === "pending" && "border-warning/40")}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
        <span className="font-mono text-[13px] text-muted-foreground">#{r.id}</span>
        <Badge tone={st.tone}>{st.text}</Badge>
        {isLive && <Badge tone="accent">canlı</Badge>}
        {r.kind === "rollback" && (
          <Badge tone="muted">
            <RotateCcw className="size-3" /> #{r.rollback_of}'e dönüş
          </Badge>
        )}
        <span className="min-w-0 flex-1 truncate text-[14px]">{r.message || <span className="text-muted-foreground">mesaj yok</span>}</span>
        <div className="flex items-center gap-1.5 text-[12.5px] text-muted-foreground">
          <span className="text-foreground">{r.author}</span>
          <ArrowRight className="size-3" />
          <span className={r.approver ? "text-foreground" : ""}>{r.approver ?? "—"}</span>
          <span>· {ago(r.decided_at ?? r.created_at)}</span>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t border-border px-4 py-2.5">
        {r.servers.map((s) => (
          <Badge key={s} tone="neutral">
            {s}
          </Badge>
        ))}
        <span className="text-[12.5px] text-muted-foreground">{r.changes} değişiklik</span>
        <button onClick={toggle} className="flex items-center gap-1 text-[12.5px] text-muted-foreground hover:text-foreground">
          diff <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} />
        </button>
        <div className="ml-auto flex items-center gap-2">
          {r.status === "pending" && own && <span className="text-[12px] text-muted-foreground">kendi önerini onaylayamazsın</span>}
          {r.status === "pending" && (
            <>
              <Button size="sm" variant="danger" disabled={!canManageAll} onClick={() => run(api.reject(r.id), store, { loading: "Reddediliyor", success: `#${r.id} reddedildi` })}>
                Reddet
              </Button>
              <Button size="sm" variant="primary" disabled={!canAct} onClick={() => run(api.approve(r.id), store, { loading: "Yayınlanıyor", success: `#${r.id} yayında` })}>
                Onayla ve yayınla
              </Button>
            </>
          )}
          {r.status === "published" && !isLive && (
            <Button size="sm" disabled={!canManageAll} onClick={() => run(api.rollback(r.id), store, { loading: "Geri dönülüyor", success: (x) => `#${x.id} ile #${r.id}'e dönüldü` })}>
              <RotateCcw className="size-3.5" /> Buna dön
            </Button>
          )}
        </div>
      </div>
      {open && diff && (
        <div className="border-t border-border p-3">
          <DiffView diff={diff} />
        </div>
      )}
    </div>
  )
}

export function Releases({ store }: { store: Store }) {
  const liveId = Math.max(0, ...store.releases.filter((r) => r.status === "published").map((r) => r.id))
  const pending = store.releases.filter((r) => r.status === "pending")
  const history = store.releases.filter((r) => r.status !== "pending")
  return (
    <div className="grid gap-5">
      <Card>
        <CardHeader title="Onay bekleyenler" hint="önereni dışında, sahip ekipten biri onaylar" />
        <Panel className="grid gap-2.5 p-3">
          {pending.length === 0 ? <Empty>Onay bekleyen release yok.</Empty> : pending.map((r) => <ReleaseRow key={r.id} r={r} liveId={liveId} store={store} />)}
        </Panel>
      </Card>
      <Card>
        <CardHeader title="Geçmiş" hint="yayınlanan, reddedilen ve eskiyen tüm release'ler" />
        <Panel className="grid gap-2.5 p-3">
          {history.map((r) => (
            <ReleaseRow key={r.id} r={r} liveId={liveId} store={store} />
          ))}
        </Panel>
      </Card>
    </div>
  )
}
