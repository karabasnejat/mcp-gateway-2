import { useEffect, useState } from "react"
import { KeyRound, ShieldAlert } from "lucide-react"
import { api } from "@/api"
import { Button, Card, CardHeader, Field, Input, Panel } from "@/components/kit"
import { run } from "@/views/run"
import type { Store } from "@/store"
import { cn } from "@/lib/utils"

export function Register({ store, onDone }: { store: Store; onDone: () => void }) {
  const me = store.me
  const teams = me ? (me.is_admin ? [...new Set([...me.teams, ...store.servers.map((s) => s.owner_team)])] : me.teams) : []
  const [kind, setKind] = useState<"native" | "thirdparty">("native")
  const [form, setForm] = useState({ name: "", upstream: "", owner_team: teams[0] ?? "", description: "", audience: "", groups: "" })
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }))
  useEffect(() => {
    if (!form.owner_team && teams[0]) setForm((f) => ({ ...f, owner_team: teams[0] }))
  }, [teams, form.owner_team])

  if (!me || !me.can_register) {
    return (
      <Card>
        <Panel className="flex flex-col items-center gap-3 py-12 text-center">
          <ShieldAlert className="size-8 text-primary" />
          <h3 className="text-[17px] font-semibold">MCP sunucusu kaydetme yetkin yok</h3>
          <p className="max-w-md text-[14px] text-muted-foreground">
            Kayıt için token'ında <code className="font-mono text-foreground">mcp-registrar</code> rolü olmalı ve sunucuyu yalnızca üyesi olduğun bir ekip adına kaydedebilirsin.
            Kaydettiğin sunucu varsayılan olarak yalnızca o ekibe açık olur.
          </p>
          {!me && <p className="text-[13px] text-muted-foreground">Önce Hesap sekmesinden giriş yap.</p>}
        </Panel>
      </Card>
    )
  }

  const groups = form.groups.split(",").map((g) => g.trim()).filter(Boolean)
  const valid = /^[a-z][a-z0-9-]{1,40}$/.test(form.name) && /^https?:\/\//.test(form.upstream) && !!form.owner_team && (kind === "native" || !!form.audience)

  return (
    <Card>
      <CardHeader title="MCP sunucusu kaydet" hint="sunucu kapalı başlar; araçlarını crawler listTools ile çeker" />
      <Panel className="grid gap-5">
        <div className="inline-flex w-fit rounded-full border border-border bg-card p-1">
          {(["native", "thirdparty"] as const).map((k) => (
            <button
              key={k}
              onClick={() => setKind(k)}
              className={cn("rounded-full px-4 py-1.5 text-[13px] font-medium transition-colors", kind === k ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground")}
            >
              {k === "native" ? "Ekibimizin MCP sunucusu" : "3. parti MCP sunucusu"}
            </button>
          ))}
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          <Field label="Ad" hint="gateway'de /<ad>/mcp olur; küçük harf, rakam, tire">
            <Input value={form.name} onChange={set("name")} placeholder="payments-tools" />
          </Field>
          <Field label="Sahip ekip" hint="yalnızca üyesi olduğun ekipler">
            <select value={form.owner_team} onChange={set("owner_team")} className="h-10 rounded-xl border border-input bg-background px-3 text-sm outline-none focus:ring-2 focus:ring-ring/40">
              {teams.map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </Field>
          <Field label="MCP URL" hint="Streamable HTTP endpoint'i">
            <Input value={form.upstream} onChange={set("upstream")} placeholder="http://payments-tools:8000/mcp" />
          </Field>
          {kind === "thirdparty" ? (
            <Field label="Token audience" hint="gateway, kullanıcının token'ını bu audience için takas eder (RFC 8693)">
              <Input value={form.audience} onChange={set("audience")} placeholder="jira" />
            </Field>
          ) : (
            <Field label="Açıklama">
              <Input value={form.description} onChange={set("description")} placeholder="Ödeme işlemlerini sorgulama araçları" />
            </Field>
          )}
        </div>
        <Field
          label="Erişim"
          hint={groups.length ? `Yalnızca şu gruplar/roller: ${groups.join(", ")}` : `Boş bırakırsan yalnızca ${form.owner_team || "sahip ekip"} kullanabilir`}
        >
          <Input value={form.groups} onChange={set("groups")} placeholder="ör. payments-team, sre (virgülle)" />
        </Field>
        <div className="flex items-center gap-3 rounded-2xl border border-border bg-card px-4 py-3 text-[13px] text-muted-foreground">
          <KeyRound className="size-4 shrink-0 text-primary" />
          <span>
            <b className="font-medium text-foreground">{me.sub}</b> olarak kaydedilecek. Canlıya çıkması için araçları açıp release önermen ve ekibinden birinin onaylaması gerekir.
          </span>
        </div>
        <div className="flex justify-end">
          <Button
            variant="primary"
            disabled={!valid}
            onClick={async () => {
              const ok = await run(
                api.register({
                  name: form.name, kind, upstream: form.upstream, owner_team: form.owner_team, description: form.description,
                  audience: kind === "thirdparty" ? form.audience : undefined, allowed_groups: groups.length ? groups : undefined,
                }),
                store,
                { loading: "Kaydediliyor", success: (s) => `${s.name} kaydedildi; araçlar crawler'ın sıradaki turunda gelecek` },
              )
              if (ok) onDone()
            }}
          >
            Kaydet
          </Button>
        </div>
      </Panel>
    </Card>
  )
}
