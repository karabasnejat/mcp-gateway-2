import { useMemo, useState } from "react"
import { Lock, Plug, Search, ShieldCheck, Users, X } from "lucide-react"
import { api, type Rule, type Server, type Tool } from "@/api"
import { Badge, Button, Card, Empty, Input, KIND_LABEL, Panel, Switch, Textarea } from "@/components/kit"
import { CodeBlock } from "@/components/ui/code-block"
import { DeleteButton } from "@/components/ui/delete-button"
import { run } from "@/views/run"
import type { Store } from "@/store"

const GATEWAY = `${location.protocol}//${location.hostname}:8080`

function describeRule(r: Rule): string {
  const parts: string[] = []
  if (r.actor_types) parts.push(r.actor_types.join("/"))
  if (r.groups) parts.push(r.groups.join(" | "))
  if (r.subjects) parts.push(`kişi: ${r.subjects.join(", ")}`)
  if (r.has_obo !== undefined) parts.push(r.has_obo ? "kullanıcı adına" : "kendi adına")
  return parts.join(" · ") || "herkes"
}

function Access({ server, editable, store }: { server: Server; editable: boolean; store: Store }) {
  const [group, setGroup] = useState("")
  const allow = server.policy?.allow ?? null
  const save = (next: Rule[] | null, msg: string) =>
    run(api.policy(server.name, { ...server.policy, allow: next }), store, { loading: "Erişim güncelleniyor", success: msg })

  return (
    <div className="grid gap-2.5">
      <div className="flex items-center gap-2 text-[13px] font-medium">
        <ShieldCheck className="size-4 text-primary" /> Kimler kullanabilir
      </div>
      <div className="flex flex-wrap gap-1.5">
        {allow === null ? (
          <Badge tone="accent">
            <Lock className="size-3" /> yalnızca {server.owner_team} (varsayılan)
          </Badge>
        ) : allow.length === 0 ? (
          <Badge tone="warning">kimse</Badge>
        ) : (
          allow.map((r, i) => (
            <Badge key={i} tone="neutral" className="pr-1">
              <Users className="size-3 text-muted-foreground" />
              {describeRule(r)}
              {editable && (
                <button
                  aria-label="Kuralı kaldır"
                  className="ml-0.5 rounded-full p-0.5 hover:bg-background"
                  onClick={() => save(allow.filter((_, j) => j !== i), "Kural kaldırıldı (draft)")}
                >
                  <X className="size-3" />
                </button>
              )}
            </Badge>
          ))
        )}
      </div>
      {editable && (
        <div className="flex gap-2">
          <Input className="h-8 rounded-full text-[13px]" value={group} onChange={(e) => setGroup(e.target.value)} placeholder="grup / rol adı, ör. sre" />
          <Button
            size="sm"
            className="shrink-0 whitespace-nowrap"
            disabled={!group.trim()}
            onClick={() =>
              save([...(allow ?? [{ groups: [server.owner_team] }]), { groups: [group.trim()] }], `${group.trim()} eklendi (draft)`).then(() => setGroup(""))
            }
          >
            Erişim ver
          </Button>
        </div>
      )}
    </div>
  )
}

function ToolRow({ server, tool, editable, store }: { server: Server; tool: Tool; editable: boolean; store: Store }) {
  const [text, setText] = useState(tool.effective_description)
  const dirty = text.trim() !== tool.effective_description.trim()
  return (
    <div className="grid gap-3 border-t border-border py-3.5 first:border-t-0 md:grid-cols-[190px_1fr_auto] md:items-start">
      <div className="flex items-center gap-2.5 md:flex-col md:items-start md:gap-1.5">
        <code className="font-mono text-[13px] font-medium">{tool.name}</code>
        <div className="flex items-center gap-1.5">
          <Badge tone={tool.enabled ? "success" : "muted"}>{tool.enabled ? "açık" : "kapalı"}</Badge>
          <span className="text-[11.5px] text-muted-foreground">{tool.description_override ? "override" : tool.description_source}</span>
        </div>
      </div>
      <Textarea value={text} onChange={(e) => setText(e.target.value)} disabled={!editable} rows={2} />
      <div className="flex items-center gap-2 md:flex-col md:items-end">
        <Switch
          label={`${tool.name} aç/kapat`}
          checked={tool.enabled}
          disabled={!editable}
          onChange={(on) => run(api.setTool(server.name, tool.name, on), store, { loading: "Kaydediliyor", success: on ? "Araç açıldı (draft)" : "Araç kapatıldı (draft)" })}
        />
        {editable && dirty && (
          <Button size="sm" onClick={() => run(api.override(server.name, tool.name, text.trim()), store, { loading: "Kaydediliyor", success: "Açıklama draft'a yazıldı" })}>
            Kaydet
          </Button>
        )}
        {editable && tool.description_override && !dirty && (
          <div title="Override'ı kaldır" className="scale-[0.8]">
            <DeleteButton onConfirm={() => run(api.override(server.name, tool.name, null), store, { loading: "Kaldırılıyor", success: "Override kaldırıldı (draft)" }).then(() => setText(tool.description))} />
          </div>
        )}
      </div>
    </div>
  )
}

function ServerCard({ server, store }: { server: Server; store: Store }) {
  const editable = store.canManage(server.owner_team)
  const [connect, setConnect] = useState(false)
  const enabledTools = server.tools.filter((t) => t.enabled).length
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2.5 px-3.5 pb-2.5 pt-2">
        <h3 className="text-[16px] font-semibold tracking-tight">{server.name}</h3>
        <Badge>{KIND_LABEL[server.kind]}</Badge>
        <Badge tone="muted">{server.owner_team}</Badge>
        {server.source === "manual" && <Badge tone="accent">{server.created_by} kaydetti</Badge>}
        {server.source === "heartbeat" && <Badge tone="muted">heartbeat</Badge>}
        <div className="ml-auto flex items-center gap-2.5">
          {!editable && store.me && (
            <span className="flex items-center gap-1 text-[12px] text-muted-foreground">
              <Lock className="size-3.5" /> salt okunur
            </span>
          )}
          <Button size="sm" variant="ghost" onClick={() => setConnect((v) => !v)}>
            <Plug className="size-3.5" /> Bağlan
          </Button>
          <Switch
            label={`${server.name} aç/kapat`}
            checked={server.enabled}
            disabled={!editable}
            onChange={(on) => run(api.setServer(server.name, on), store, { loading: "Kaydediliyor", success: on ? "Sunucu açıldı (draft)" : "Sunucu kapatıldı (draft)" })}
          />
        </div>
      </div>
      <Panel className="grid gap-5">
        <div className="grid gap-5 lg:grid-cols-[1fr_340px]">
          <div className="grid content-start gap-1.5">
            <p className="text-[14px] leading-relaxed">{server.description || <span className="text-muted-foreground">Açıklama yok</span>}</p>
            <code className="break-all font-mono text-[12px] text-muted-foreground">{server.upstream}</code>
            <span className="text-[12px] text-muted-foreground">{enabledTools}/{server.tools.length} araç açık</span>
          </div>
          <Access server={server} editable={editable} store={store} />
        </div>
        {connect && (
          <CodeBlock
            language="bash"
            filename="Claude Code'a bağla"
            accent="#FF5B24"
            code={`TOKEN=$(python scripts/get_token.py "$USER" --groups ${server.owner_team})\nclaude mcp add --transport http ${server.name} ${GATEWAY}/${server.name}/mcp \\\n  --header "Authorization: Bearer $TOKEN"`}
          />
        )}
        <div>
          {server.tools.length === 0 ? (
            <Empty>Araçlar henüz keşfedilmedi. Crawler bir sonraki turda listTools ile çekecek.</Empty>
          ) : (
            server.tools.map((t) => <ToolRow key={`${t.name}:${t.effective_description}`} server={server} tool={t} editable={editable} store={store} />)
          )}
        </div>
      </Panel>
    </Card>
  )
}

export function Catalog({ store }: { store: Store }) {
  const [q, setQ] = useState("")
  const [mine, setMine] = useState(false)
  const list = useMemo(
    () =>
      store.servers.filter(
        (s) =>
          (!mine || store.canManage(s.owner_team)) &&
          `${s.name} ${s.description} ${s.owner_team} ${s.tools.map((t) => t.name).join(" ")}`.toLowerCase().includes(q.toLowerCase()),
      ),
    [store, q, mine],
  )
  return (
    <div className="grid gap-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input className="rounded-full pl-10" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Sunucu, araç ya da ekip ara" />
        </div>
        <label className="flex items-center gap-2.5 text-[13px]">
          <Switch label="Yalnızca yönetebildiklerim" checked={mine} onChange={setMine} disabled={!store.me} />
          Yalnızca yönetebildiklerim
        </label>
      </div>
      <p className="text-[13px] text-muted-foreground">
        Buradaki değişiklikler <b className="font-medium text-foreground">draft</b>'a yazılır; canlıya çıkması için release önerip ekibinden birine onaylatman gerekir.
      </p>
      {list.length === 0 ? <Empty>Eşleşen sunucu yok.</Empty> : list.map((s) => <ServerCard key={s.name} server={s} store={store} />)}
    </div>
  )
}
