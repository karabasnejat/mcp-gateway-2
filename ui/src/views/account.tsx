import { useState } from "react"
import { Check, LogOut } from "lucide-react"
import { claimsOf, getToken, setToken } from "@/api"
import { Badge, Button, Card, CardHeader, Panel, Textarea } from "@/components/kit"
import { ThemeSelector } from "@/components/ui/theme-selector"
import { toast } from "@/components/ui/toast"
import type { Store } from "@/store"
import { cn } from "@/lib/utils"

// Demo kişileri: kim neyi yapabilir, görmek için aralarında geçiş yap
const PERSONAS = [
  { sub: "maya", groups: ["identity-team"], role: "users sunucusunun sahibi; release önerir" },
  { sub: "omer", groups: ["identity-team"], role: "aynı ekipten; maya'nın önerisini onaylar" },
  { sub: "deniz", groups: ["payments-team", "mcp-registrar"], role: "MCP sunucusu kaydedebilir (payments-team adına)" },
  { sub: "ece", groups: ["payments-team"], role: "payments-team üyesi; deniz'in önerisini onaylar" },
  { sub: "alice", groups: ["support"], role: "destek; sunucuları kullanır ama yönetemez" },
  { sub: "root", groups: ["platform-admins"], role: "platform yöneticisi; her şeyi yönetir" },
]

export function Account({ store }: { store: Store }) {
  const [raw, setRaw] = useState("")
  const current = claimsOf(getToken())
  const [theme, setTheme] = useState(document.documentElement.classList.contains("dark") ? "dark" : "light")

  const use = async (token: string, who: string) => {
    setToken(token)
    await store.refresh()
    toast.success(`${who} olarak giriş yapıldı`)
  }
  const switchTo = async (p: (typeof PERSONAS)[number]) => {
    const r = await fetch("/v1/dev/token", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ sub: p.sub, groups: p.groups }) })
    if (!r.ok) return toast.error("Geliştirme girişi kapalı; token'ı elle yapıştır")
    await use((await r.json()).access_token, p.sub)
  }

  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_360px]">
      <Card>
        <CardHeader title="Kişi değiştir" hint="yalnızca geliştirme: mock IdP'den token alır" />
        <Panel className="grid gap-2.5 p-3 sm:grid-cols-2">
          {PERSONAS.map((p) => {
            const active = current?.sub === p.sub && JSON.stringify(current?.groups) === JSON.stringify(p.groups)
            return (
              <button
                key={p.sub}
                onClick={() => switchTo(p)}
                className={cn(
                  "group grid gap-2 rounded-2xl border border-border bg-card p-4 text-left transition-colors hover:border-primary/50",
                  active && "border-primary/70 bg-primary/[0.06]",
                )}
              >
                <div className="flex items-center gap-2.5">
                  <span className="grid size-8 place-items-center rounded-full bg-secondary text-[13px] font-semibold uppercase">{p.sub[0]}</span>
                  <span className="text-[15px] font-semibold">{p.sub}</span>
                  {active && <Check className="ml-auto size-4 text-primary" />}
                </div>
                <div className="flex flex-wrap gap-1">
                  {p.groups.map((g) => (
                    <Badge key={g} tone={g === "mcp-registrar" || g === "platform-admins" ? "accent" : "neutral"}>
                      {g}
                    </Badge>
                  ))}
                </div>
                <span className="text-[12.5px] leading-snug text-muted-foreground">{p.role}</span>
              </button>
            )
          })}
        </Panel>
      </Card>

      <div className="grid content-start gap-5">
        <Card>
          <CardHeader title="Oturum" />
          <Panel className="grid gap-3">
            {store.me ? (
              <>
                <div className="text-[15px] font-semibold">{store.me.sub}</div>
                <div className="flex flex-wrap gap-1">
                  {store.me.groups.map((g) => (
                    <Badge key={g}>{g}</Badge>
                  ))}
                </div>
                <div className="grid gap-1 text-[12.5px] text-muted-foreground">
                  <span>{store.me.can_register ? "✓ MCP sunucusu kaydedebilir" : "✗ MCP sunucusu kaydedemez"}</span>
                  <span>{store.me.is_admin ? "✓ tüm sunucuları yönetir" : `✓ yönetir: ${store.me.teams.join(", ") || "hiçbiri"}`}</span>
                </div>
                <Button size="sm" variant="ghost" className="w-fit" onClick={() => use("", "anonim").then(() => setRaw(""))}>
                  <LogOut className="size-3.5" /> Çıkış
                </Button>
              </>
            ) : (
              <p className="text-[13px] text-muted-foreground">Giriş yapılmadı. Katalog salt okunur.</p>
            )}
            <Textarea value={raw} onChange={(e) => setRaw(e.target.value)} placeholder="ya da bir Bearer token yapıştır (scripts/get_token.py)" className="font-mono text-[11.5px]" />
            <Button size="sm" disabled={!raw.trim()} onClick={() => use(raw, claimsOf(raw)?.sub ?? "token")}>
              Token'ı kullan
            </Button>
          </Panel>
        </Card>
        <Card>
          <CardHeader title="Görünüm" />
          <Panel className="p-3">
            <ThemeSelector
              value={theme}
              onChange={(v) => {
                setTheme(v)
                document.documentElement.classList.toggle("dark", v === "dark")
                localStorage.setItem("mcpgw.theme", v)
              }}
            />
          </Panel>
        </Card>
      </div>
    </div>
  )
}
