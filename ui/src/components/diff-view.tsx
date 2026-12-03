import type { DiffEntry } from "@/api"
import { Badge, Empty } from "@/components/kit"

const LABEL: Record<string, { text: string; tone: "success" | "warning" | "accent" | "muted" }> = {
  server_added: { text: "sunucu açıldı", tone: "success" },
  server_removed: { text: "sunucu kapandı", tone: "warning" },
  server_changed: { text: "sunucu değişti", tone: "accent" },
  tool_added: { text: "araç açıldı", tone: "success" },
  tool_removed: { text: "araç kapandı", tone: "warning" },
  tool_changed: { text: "araç değişti", tone: "accent" },
}

const fmt = (v: unknown) => (typeof v === "string" ? v : JSON.stringify(v, null, 2))

export function DiffView({ diff, empty = "Fark yok." }: { diff: DiffEntry[]; empty?: string }) {
  if (!diff.length) return <Empty>{empty}</Empty>
  return (
    <div className="grid gap-2">
      {diff.map((d, i) => {
        const l = LABEL[d.op] ?? { text: d.op, tone: "muted" as const }
        const changed = d.op.endsWith("changed")
        const added = d.op === "tool_added" ? (d.after as { description?: string })?.description : null
        return (
          <div key={i} className="overflow-hidden rounded-2xl border border-border bg-card">
            <div className="flex flex-wrap items-center gap-2 px-3.5 py-2.5">
              <Badge tone={l.tone}>{l.text}</Badge>
              <code className="font-mono text-[12.5px]">
                {d.server}
                {d.tool && <span className="text-muted-foreground">.{d.tool}</span>}
              </code>
              {d.field && <span className="font-mono text-[12px] text-muted-foreground">· {d.field}</span>}
            </div>
            {changed && (
              <div className="grid border-t border-border font-mono text-[12px] leading-relaxed">
                <pre className="whitespace-pre-wrap break-words bg-destructive/[0.07] px-3.5 py-2 text-foreground/80">− {fmt(d.before)}</pre>
                <pre className="whitespace-pre-wrap break-words bg-success/[0.08] px-3.5 py-2">+ {fmt(d.after)}</pre>
              </div>
            )}
            {added && (
              <p className="border-t border-border px-3.5 py-2 text-[13px] text-muted-foreground">{added}</p>
            )}
          </div>
        )
      })}
    </div>
  )
}
