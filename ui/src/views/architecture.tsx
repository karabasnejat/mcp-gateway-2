import { useEffect, useState } from "react"
import { motion, useReducedMotion } from "motion/react"
import { ArrowRight, FileCode2, MousePointerClick } from "lucide-react"
import { Badge, Card, CardHeader, Panel } from "@/components/kit"
import { CodeBlock } from "@/components/ui/code-block"
import { ArchitectureDiagram } from "@/views/architecture-diagram"
import { LIFECYCLE, NODES, PIPELINE, UBER_MAP, type NodeId } from "@/views/architecture-data"
import { SteGuide } from "@/views/ste-guide"
import { cn } from "@/lib/utils"

function NodeDetail({ id }: { id: NodeId }) {
  const n = NODES[id]
  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_1fr]">
      <div className="grid content-start gap-3">
        <div className="flex flex-wrap items-baseline gap-2">
          <h3 className="text-[18px] font-semibold tracking-tight">{n.title}</h3>
          <span className="text-[13px] text-muted-foreground">{n.subtitle}</span>
        </div>
        <p className="text-[14px] leading-relaxed">{n.what}</p>
        <div className="rounded-2xl border border-border bg-card px-4 py-3">
          <div className="mb-1 text-[11px] font-semibold uppercase tracking-[0.1em] text-primary">Uber'deki karşılığı</div>
          <p className="text-[13.5px] text-muted-foreground">{n.uber}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <FileCode2 className="size-4 text-muted-foreground" />
          {n.code.map((c) => (
            <code key={c} className="rounded-md bg-secondary px-2 py-0.5 font-mono text-[12px]">
              {c}
            </code>
          ))}
        </div>
      </div>
      <div className="content-start">
        {n.example ? (
          <CodeBlock code={n.example.code} language={n.example.lang} filename="Örnek" accent="#FF5B24" />
        ) : (
          <div className="grid h-full place-items-center rounded-2xl border border-dashed border-border p-6 text-center text-[13px] text-muted-foreground">
            Bu bileşenin örneği için diyagramda Gateway, Omni MCP, Registry ya da gw CLI'a tıkla.
          </div>
        )}
      </div>
    </div>
  )
}

function Pipeline() {
  const reduced = useReducedMotion()
  const [active, setActive] = useState(0)
  const [paused, setPaused] = useState(false)
  useEffect(() => {
    if (reduced || paused) return
    const t = setInterval(() => setActive((a) => (a + 1) % PIPELINE.length), 1800)
    return () => clearInterval(t)
  }, [reduced, paused])
  const step = PIPELINE[active]
  return (
    <div className="grid gap-4" onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}>
      <div className="flex flex-wrap items-center gap-1.5">
        {PIPELINE.map((p, i) => (
          <div key={p.name} className="flex items-center gap-1.5">
            <button
              onClick={() => setActive(i)}
              className={cn(
                "relative h-9 rounded-full border border-border px-3.5 text-[13px] font-medium transition-colors",
                i === active ? "text-primary-foreground" : "bg-card text-muted-foreground hover:text-foreground",
              )}
            >
              {i === active && (
                <motion.span
                  layoutId="pipeline-active"
                  className="absolute inset-0 rounded-full bg-gradient-to-b from-[#ff6c33] to-[#ef4a10]"
                  transition={{ type: "spring", stiffness: 420, damping: 34 }}
                />
              )}
              <span className="relative">
                {i + 1}. {p.name}
              </span>
            </button>
            {i < PIPELINE.length - 1 && <ArrowRight className="size-3.5 text-muted-foreground/60" />}
          </div>
        ))}
      </div>
      <motion.div
        key={step.name}
        initial={reduced ? false : { opacity: 0, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        className="grid gap-3 rounded-2xl border border-border bg-card p-4 md:grid-cols-[1fr_auto] md:items-center"
      >
        <div className="grid gap-1">
          <div className="flex items-center gap-2">
            <span className="text-[15px] font-semibold">{step.name}</span>
            <code className="font-mono text-[12px] text-muted-foreground">mcpgw/gateway/{step.file}</code>
          </div>
          <p className="text-[13.5px] text-muted-foreground">{step.text}</p>
        </div>
        <code className="rounded-xl bg-secondary px-3 py-2 font-mono text-[12px]">{step.sample}</code>
      </motion.div>
    </div>
  )
}

export function Architecture() {
  const [selected, setSelected] = useState<NodeId>("gateway")
  return (
    <div className="grid gap-5">
      <Card>
        <CardHeader
          title="Bileşen haritası"
          hint="Uber MCP Gateway mimarisinin bu POC'taki karşılığı"
          right={
            <span className="flex items-center gap-1.5 text-[12.5px] text-muted-foreground">
              <MousePointerClick className="size-3.5" /> bir kutuya tıkla
            </span>
          }
        />
        <Panel className="grid gap-5 p-3 md:p-4">
          <div className="overflow-x-auto">
            <ArchitectureDiagram selected={selected} onSelect={setSelected} />
          </div>
          <div className="flex flex-wrap gap-3 text-[12px] text-muted-foreground">
            <span className="flex items-center gap-1.5"><span className="h-0.5 w-6 bg-primary" /> istek yolu</span>
            <span className="flex items-center gap-1.5"><span className="h-0.5 w-6 border-t border-dashed border-muted-foreground" /> config, kimlik, keşif, telemetri</span>
            <span className="flex items-center gap-1.5"><span className="size-3 rounded-sm bg-primary/20" /> güvenlik katmanı (ABAC, redaction)</span>
          </div>
          <div className="border-t border-border pt-5">
            <NodeDetail id={selected} />
          </div>
        </Panel>
      </Card>

      <div className="grid gap-5 xl:grid-cols-[1.25fr_1fr]">
        <Card>
          <CardHeader title="Bir tools/call'un yolculuğu" hint="her çağrı aynı 7 katmandan geçer" />
          <Panel>
            <Pipeline />
          </Panel>
        </Card>
        <Card>
          <CardHeader title="Yönetişim yaşam döngüsü" hint="keşif ≠ yayın" />
          <Panel className="grid gap-2 p-3">
            {LIFECYCLE.map((s, i) => (
              <div key={s.name} className="grid grid-cols-[26px_1fr] items-start gap-2.5 rounded-xl px-2 py-1.5">
                <span className="grid size-6 place-items-center rounded-full bg-primary/15 font-mono text-[11.5px] font-semibold text-primary">{i + 1}</span>
                <div className="grid gap-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[14px] font-semibold">{s.name}</span>
                    <Badge tone="muted">{s.who}</Badge>
                  </div>
                  <span className="text-[13px] text-muted-foreground">{s.text}</span>
                </div>
              </div>
            ))}
          </Panel>
        </Card>
      </div>

      <Card>
        <CardHeader title="Uber ↔ bu POC" hint="yazıdaki her kavramın karşılığı" />
        <Panel className="overflow-x-auto p-0">
          <table className="w-full min-w-[720px] text-[13.5px]">
            <thead>
              <tr className="border-b border-border text-left text-[12px] text-muted-foreground">
                <th className="px-5 py-3 font-medium">Uber MCP Gateway</th>
                <th className="px-5 py-3 font-medium">Bu POC</th>
                <th className="px-5 py-3 font-medium">Kod</th>
              </tr>
            </thead>
            <tbody>
              {UBER_MAP.map(([u, ours, code]) => (
                <tr key={u} className="border-b border-border/60 last:border-0">
                  <td className="px-5 py-2.5 font-medium">{u}</td>
                  <td className="px-5 py-2.5 text-muted-foreground">{ours}</td>
                  <td className="px-5 py-2.5"><code className="font-mono text-[12px]">{code}</code></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </Card>

      <Card>
        <CardHeader title="Kullanım kılavuzu" hint="örneklerle, adım adım" />
        <Panel className="p-3">
          <SteGuide />
        </Panel>
      </Card>
    </div>
  )
}
