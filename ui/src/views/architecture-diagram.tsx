// Uber yazısındaki şemalara benzer, tıklanabilir mimari diyagramı. Renkler temadan gelir (açık/koyu).
import type { ReactNode } from "react"
import { cn } from "@/lib/utils"
import { NODES, type NodeId } from "@/views/architecture-data"

type Box = { x: number; y: number; w: number; h: number }

const BOX: Record<NodeId, Box> = {
  agent: { x: 32, y: 80, w: 164, h: 58 },
  cli: { x: 32, y: 158, w: 164, h: 58 },
  ui: { x: 32, y: 420, w: 164, h: 58 },
  gateway: { x: 272, y: 80, w: 480, h: 58 },
  omni: { x: 588, y: 154, w: 164, h: 50 },
  users: { x: 828, y: 78, w: 300, h: 50 },
  trips: { x: 828, y: 140, w: 300, h: 50 },
  logs: { x: 828, y: 202, w: 300, h: 50 },
  issues: { x: 828, y: 264, w: 300, h: 50 },
  registry: { x: 272, y: 410, w: 236, h: 70 },
  crawler: { x: 528, y: 410, w: 224, h: 70 },
  idp: { x: 272, y: 510, w: 236, h: 62 },
  sources: { x: 528, y: 510, w: 224, h: 62 },
  metrics: { x: 828, y: 410, w: 144, h: 62 },
  traces: { x: 984, y: 410, w: 144, h: 62 },
}

const STAGES = ["AuthN", "ABAC", "Rate limit", "Handler", "Projection", "Redaction", "Telemetri"]

function Zone({ x, y, w, h, label }: Box & { label: string }) {
  return (
    <g>
      <rect x={x} y={y} width={w} height={h} rx={20} className="fill-surface stroke-border" strokeDasharray="4 5" />
      <text x={x + 16} y={y + 22} className="fill-muted-foreground text-[10.5px] font-semibold tracking-[0.12em]">
        {label}
      </text>
    </g>
  )
}

function Node({ id, selected, onSelect, accent }: { id: NodeId; selected: boolean; onSelect: (id: NodeId) => void; accent?: boolean }) {
  const b = BOX[id]
  const n = NODES[id]
  return (
    <g
      role="button"
      tabIndex={0}
      aria-label={n.title}
      onClick={() => onSelect(id)}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onSelect(id)}
      className="cursor-pointer outline-none [&:focus-visible>rect]:stroke-primary"
    >
      <rect
        x={b.x}
        y={b.y}
        width={b.w}
        height={b.h}
        rx={14}
        className={cn(
          "transition-colors",
          selected ? "fill-primary/15 stroke-primary" : accent ? "fill-card stroke-primary/50" : "fill-card stroke-border hover:stroke-muted-foreground",
        )}
        strokeWidth={selected ? 1.6 : 1}
      />
      <text x={b.x + 14} y={b.y + b.h / 2 - 3} className="fill-foreground text-[13px] font-semibold">
        {n.title}
      </text>
      <text x={b.x + 14} y={b.y + b.h / 2 + 13} className="fill-muted-foreground text-[11px]">
        {n.subtitle}
      </text>
    </g>
  )
}

function Edge({ d, label, lx, ly, dashed, flow }: { d: string; label?: string; lx?: number; ly?: number; dashed?: boolean; flow?: boolean }) {
  return (
    <g>
      <path
        d={d}
        fill="none"
        markerEnd="url(#arrow)"
        className={cn("stroke-muted-foreground/70", flow && "stroke-primary arch-flow")}
        strokeWidth={flow ? 1.6 : 1.2}
        strokeDasharray={dashed ? "3 4" : flow ? "6 6" : undefined}
      />
      {label && (
        <text x={lx} y={ly} className="fill-muted-foreground text-[10.5px]">
          {label}
        </text>
      )}
    </g>
  )
}

export function ArchitectureDiagram({ selected, onSelect }: { selected: NodeId; onSelect: (id: NodeId) => void }) {
  const node = (id: NodeId, accent?: boolean): ReactNode => <Node key={id} id={id} selected={selected === id} onSelect={onSelect} accent={accent} />
  return (
    <svg viewBox="0 0 1160 620" className="h-auto w-full min-w-[860px]" role="img" aria-label="MCP Gateway mimari diyagramı">
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" className="fill-muted-foreground" />
        </marker>
      </defs>

      <Zone x={16} y={40} w={196} h={290} label="İSTEMCİLER" />
      <Zone x={252} y={40} w={520} h={290} label="DATA PLANE · GATEWAY :8080" />
      <Zone x={812} y={40} w={332} h={290} label="UPSTREAM'LER (DEĞİŞTİRİLMEDEN)" />
      <Zone x={16} y={370} w={196} h={230} label="YÖNETİM" />
      <Zone x={252} y={370} w={520} h={230} label="CONTROL PLANE" />
      <Zone x={812} y={370} w={332} h={150} label="GÖZLEMLENEBİLİRLİK" />

      {/* istek hattı */}
      <text x={272} y={228} className="fill-muted-foreground text-[10.5px] font-semibold tracking-[0.12em]">
        HER tools/call İÇİN
      </text>
      {STAGES.map((s, i) => {
        const row = i < 4 ? 0 : 1
        const col = i < 4 ? i : i - 4
        const x = 272 + col * 122
        const y = 238 + row * 46
        return (
          <g key={s}>
            <rect x={x} y={y} width={110} height={34} rx={17} className={cn("stroke-border", i === 1 || i === 5 ? "fill-primary/10" : "fill-card")} />
            <text x={x + 55} y={y + 21} textAnchor="middle" className="fill-foreground text-[11.5px] font-medium">
              {i + 1}. {s}
            </text>
            {i !== 3 && i !== 6 && <path d={`M${x + 110} ${y + 17} h12`} className="stroke-muted-foreground/60" markerEnd="url(#arrow)" />}
          </g>
        )
      })}
      {/* 4. adımdan 5. adıma: satır sonundan bir alt satırın başına */}
      <path d="M748 255 H 760 V 324 H 262 V 301 H 270" fill="none" markerEnd="url(#arrow)" className="stroke-muted-foreground/50" strokeDasharray="2 4" />

      {/* istemci → gateway */}
      <Edge d="M196 109 H 270" flow />
      <Edge d="M196 187 H 586" flow label="Omni üzerinden" lx={330} ly={180} />
      <Edge d="M670 154 V 140" />
      <Edge d="M196 449 H 270" label="yönetir" lx={214} ly={441} />

      {/* gateway → upstream'ler */}
      {(["users", "trips", "logs", "issues"] as NodeId[]).map((id) => {
        const b = BOX[id]
        const y = b.y + b.h / 2
        return <Edge key={id} d={`M752 109 C 790 109, 790 ${y}, 826 ${y}`} flow />
      })}
      <text x={740} y={30} className="fill-muted-foreground text-[10.5px]">
        kimlik + traceparent
      </text>

      {/* control plane */}
      <Edge d="M390 410 V 332" label="snapshot (yalnızca onaylı release)" lx={398} ly={360} />
      <Edge d="M528 445 H 510" />
      <Edge d="M640 510 V 482" />
      <Edge d="M752 430 H 790 V 332" dashed label="IDL / listTools" lx={700} ly={398} />
      <Edge d="M272 541 H 236 V 316 H 250" dashed label="JWKS · token exchange" lx={118} ly={352} />

      {/* gözlemlenebilirlik */}
      <Edge d="M772 318 H 806 V 441 H 826" dashed label="metrik · span" lx={810} ly={360} />

      {node("agent")}
      {node("cli")}
      {node("ui")}
      {node("gateway", true)}
      {node("omni")}
      {node("users")}
      {node("trips")}
      {node("logs")}
      {node("issues")}
      {node("registry", true)}
      {node("crawler")}
      {node("idp")}
      {node("sources")}
      {node("metrics")}
      {node("traces")}
    </svg>
  )
}
