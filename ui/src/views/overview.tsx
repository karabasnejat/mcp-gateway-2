import { useState } from "react"
import { api } from "@/api"
import { DiffView } from "@/components/diff-view"
import { Button, Card, CardHeader, Input, Panel } from "@/components/kit"
import { AnimatedCounter } from "@/components/ui/animated-counter"
import { run } from "@/views/run"
import type { Store } from "@/store"

function Stat({ label, value, prefix, hint }: { label: string; value: number; prefix?: string; hint?: string }) {
  return (
    <Panel className="flex flex-col gap-1.5 p-4">
      <span className="text-[12px] font-medium uppercase tracking-[0.08em] text-muted-foreground">{label}</span>
      <AnimatedCounter value={value} prefix={prefix} className="text-[34px] font-semibold leading-none tracking-tight" />
      {hint && <span className="text-[12px] text-muted-foreground">{hint}</span>}
    </Panel>
  )
}

export function Overview({ store }: { store: Store }) {
  const { servers, changes, releases, me } = store
  const [message, setMessage] = useState("")
  const live = servers.filter((s) => s.enabled)
  const liveTools = live.reduce((n, s) => n + s.tools.filter((t) => t.enabled).length, 0)
  const pending = releases.filter((r) => r.status === "pending").length
  const draft = changes?.changes ?? []
  const canPropose = !!me && changes?.servers.every((name) => store.canManage(servers.find((s) => s.name === name)?.owner_team ?? ""))

  return (
    <div className="grid gap-5">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Canlı release" value={changes?.live_release ?? 0} prefix="#" hint="gateway'in gördüğü sürüm" />
        <Stat label="Açık sunucu" value={live.length} hint={`${servers.length} kayıtlı`} />
        <Stat label="Açık araç" value={liveTools} hint="draft durumuna göre" />
        <Stat label="Onay bekleyen" value={pending} hint="release önerisi" />
      </div>

      <Card>
        <CardHeader
          title="Bekleyen değişiklikler"
          hint="çalışma kopyası ↔ canlı release"
          right={draft.length > 0 && <span className="text-[13px] text-muted-foreground">{draft.length} değişiklik</span>}
        />
        <Panel className="grid gap-4">
          <DiffView diff={draft} empty="Draft canlı release ile aynı. Katalogda bir değişiklik yapınca burada görünür." />
          {draft.length > 0 && (
            <div className="flex flex-col gap-2 sm:flex-row">
              <Input value={message} onChange={(e) => setMessage(e.target.value)} placeholder="Bu değişiklik neden yapılıyor?" />
              <Button
                variant="primary"
                className="shrink-0 whitespace-nowrap"
                disabled={!canPropose}
                title={canPropose ? "" : "Etkilenen sunucuların sahibi ekipte olmalısın"}
                onClick={() =>
                  run(api.propose(message), store, {
                    loading: "Release öneriliyor",
                    success: (r) => `#${r.id} önerildi, ekibinden birinin onayını bekliyor`,
                  }).then(() => setMessage(""))
                }
              >
                Release öner
              </Button>
            </div>
          )}
          {draft.length > 0 && !canPropose && (
            <p className="text-[12.5px] text-muted-foreground">
              Önermek için etkilenen sunucuların sahibi ekipte olmalısın: {changes?.servers.join(", ")}
            </p>
          )}
        </Panel>
      </Card>
    </div>
  )
}
