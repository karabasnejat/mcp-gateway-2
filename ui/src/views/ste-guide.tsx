// Kullanım kılavuzu, ASD-STE100 (Simplified Technical English) kurallarıyla:
//  - prosedür cümlesi ≤ 20 kelime, açıklayıcı cümle ≤ 25 kelime
//  - her cümlede tek talimat, emir kipi, etken çatı; kısaltma ve "-ing" isimleri yok
//  - onaylı fiiller (use, make sure, find, select, type, click, examine, wait, ask ...)
//  - risk bildirimleri adımdan ÖNCE: CAUTION (veri/güvenlik riski), NOTE (ek bilgi)
import { useState } from "react"
import { ChevronDown } from "lucide-react"
import { Badge } from "@/components/kit"
import { CodeBlock } from "@/components/ui/code-block"
import { cn } from "@/lib/utils"

type Step = { text: string; code?: { lang: string; code: string; file?: string } }
type Procedure = {
  id: string
  title: string
  tr: string // Türkçe özet (STE metni İngilizce kalır)
  purpose: string
  requirements?: string[]
  cautions?: string[]
  steps: Step[]
  notes?: string[]
}

const PROCEDURES: Procedure[] = [
  {
    id: "start",
    tr: "Python paketlerini kur, arayüzü derle, tüm servisleri seed verisiyle başlat ve http://127.0.0.1:8002/ui adresini aç. --fresh registry veritabanını siler.",
    title: "Start the system",
    purpose: "This procedure starts the gateway, the registry, the crawler, the identity provider and the mock services.",
    requirements: ["Python 3.12 with a virtual environment.", "Node.js 20 or higher."],
    steps: [
      { text: "Open a PowerShell terminal in the project folder." },
      { text: "Install the Python packages.", code: { lang: "powershell", code: "& $py -m pip install -r requirements.txt" } },
      { text: "Build the user interface.", code: { lang: "powershell", code: "cd ui; npm install; npm run build; cd .." } },
      { text: "Start all services with the seed data.", code: { lang: "powershell", code: "$env:PYTHONPATH = (Get-Location).Path\n& $py scripts\\run_all.py --fresh --seed" } },
      { text: "Make sure that the terminal shows the text \"Gateway: http://127.0.0.1:8080\"." },
      { text: "Open http://127.0.0.1:8002/ui in a web browser." },
    ],
    notes: ["The --fresh option deletes the registry database. Use this option only for a clean start."],
  },
  {
    id: "connect",
    tr: 'Katalogda sunucuyu bul, "Bağlan" ile çıkan komutu terminalde çalıştır ve Claude Code\'a soru sor. Token\'ını paylaşılan bir dosyaya koyma; senin yetkilerini taşır.',
    title: "Connect Claude Code to one MCP server",
    purpose: "This procedure gives an agent access to the tools of one server through the gateway.",
    requirements: ["A token from the identity provider.", "Access to the server. The owner team gives this access."],
    cautions: ["Do not put a token in a shared file. A token gives the same access as your identity."],
    steps: [
      { text: "Find the server on the \"Katalog\" page." },
      { text: "Make sure that the server is enabled (\"açık\")." },
      { text: "Click \"Bağlan\" on the server card." },
      { text: "Copy the command into a terminal.", code: { lang: "bash", code: 'TOKEN=$(python scripts/get_token.py alice --groups support)\nclaude mcp add --transport http users http://127.0.0.1:8080/users/mcp \\\n  --header "Authorization: Bearer $TOKEN"' } },
      { text: "Start Claude Code." },
      { text: "Ask a question that the server can answer. For example: \"Show the profile of user u-1001.\"" },
    ],
    notes: ["The gateway masks personal data, for example e-mail addresses and phone numbers, before the agent receives the result."],
  },
  {
    id: "omni",
    tr: 'Tek bir /omni/mcp endpoint\'i ekle. Ajan sırayla sunucu arar, araçları listeler, şemayı alır ve çağırır; yalnızca erişebildiğin sunucuları görür. "_fields" ile cevabı küçült.',
    title: "Use one endpoint for all servers (Omni MCP)",
    purpose: "Omni MCP gives four tools. With these tools, the agent finds only the servers and tools that it needs.",
    steps: [
      { text: "Add the Omni endpoint to Claude Code.", code: { lang: "bash", code: 'claude mcp add --transport http mcp-omni http://127.0.0.1:8080/omni/mcp \\\n  --header "Authorization: Bearer $TOKEN"' } },
      { text: "Ask the agent a question. For example: \"Find trip t-42 and show the driver name.\"" },
      { text: "Make sure that the agent calls the tools in this sequence: discover_servers, discover_tools, get_tool_schema, invoke_tool." },
    ],
    notes: [
      "Omni shows only the servers that you can use. If a server is not in the list, you do not have access to it.",
      "Add \"_fields\" to the arguments to receive only some fields. This makes the result smaller.",
    ],
  },
  {
    id: "register",
    tr: 'mcp-registrar rolüyle ve yalnızca üyesi olduğun ekip adına "Kayıt" sayfasından sunucu ekle. Crawler araçları ~30 sn\'de çeker; sunucu kapalı başlar, sonra yayınla.',
    title: "Register a new MCP server",
    purpose: "This procedure adds an MCP server of your team to the registry.",
    requirements: [
      "The role \"mcp-registrar\" in your token.",
      "Membership of the owner team.",
      "An MCP server with a Streamable HTTP endpoint.",
    ],
    cautions: ["Do not register a server for a team that you are not a member of. The registry refuses this request."],
    steps: [
      { text: "Go to the \"Kayıt\" page." },
      { text: "Select the server type: your team server or a third-party server." },
      { text: "Type the name, the MCP URL and the owner team." },
      { text: "For a third-party server, type the token audience." },
      { text: "Click \"Kaydet\"." },
      { text: "Wait approximately 30 seconds. During this time, the crawler reads the tools of the server." },
      { text: "Make sure that the tools show on the \"Katalog\" page." },
      { text: "Do the procedure \"Publish a change\"." },
    ],
    notes: ["A new server is disabled. After the release, only the owner team can use it."],
  },
  {
    id: "access",
    tr: 'Katalogda "Kimler kullanabilir" alanına grup adını yaz, "Erişim ver"e bas ve değişikliği yayınla. Tüm kuralları silsen bile sunucu yalnızca sahip ekibe açık kalır.',
    title: "Give access to a different group",
    purpose: "This procedure allows a different group to use your server.",
    steps: [
      { text: "Find your server on the \"Katalog\" page." },
      { text: "In \"Kimler kullanabilir\", type the group name. For example: \"sre\"." },
      { text: "Click \"Erişim ver\"." },
      { text: "Do the procedure \"Publish a change\"." },
    ],
    notes: [
      "If you remove all rules, only the owner team can use the server. The gateway does not open a server to all users.",
      "For more rules, edit the file policies/<server>.yaml.",
    ],
  },
  {
    id: "publish",
    tr: 'Genel bakışta diff\'i incele, gerekçeyi yaz ve release öner. Ekibinden ikinci bir kişi "Onayla ve yayınla"ya basar. Kendi önerini onaylayamazsın.',
    title: "Publish a change",
    purpose: "All changes stay in the draft until a second person of the owner team approves them.",
    steps: [
      { text: "Go to the \"Genel bakış\" page." },
      { text: "Examine the diff in \"Bekleyen değişiklikler\"." },
      { text: "Type the reason for the change." },
      { text: "Click \"Release öner\"." },
      { text: "Ask a second person of your team to approve the release." },
      { text: "The second person clicks \"Onayla ve yayınla\" on the \"Release'ler\" page." },
      { text: "Make sure that the release shows \"yayında\" and \"canlı\"." },
    ],
    notes: [
      "You cannot approve your own release.",
      "If a different release goes live first, the registry refuses your proposal. Then, propose the change again.",
    ],
  },
  {
    id: "rollback",
    tr: 'Release\'ler sayfasında son sorunsuz release\'i bulup "Buna dön"e bas. Rollback onaysız ve hemen canlıya çıkar; yalnızca sorun varsa kullan. Draft\'ı geri almaz.',
    title: "Roll back a release",
    purpose: "This procedure puts the configuration of an older release back into operation.",
    cautions: ["A rollback goes live immediately without a second approval. Use it only when a release causes a problem."],
    steps: [
      { text: "Go to the \"Release'ler\" page." },
      { text: "Find the last release that operated correctly." },
      { text: "Click \"Buna dön\"." },
      { text: "Make sure that the gateway uses the new release number.", code: { lang: "bash", code: "curl -s http://127.0.0.1:8080/healthz" } },
    ],
    notes: ["A rollback does not change the draft. Examine \"Bekleyen değişiklikler\" after the rollback."],
  },
  {
    id: "cli",
    tr: "gw ile giriş yap, erişebildiğin sunucuları listele, araç ara ve çağır. --fields yalnızca istediğin alanları, --out sonucu dosyaya yazar.",
    title: "Use the gw command line tool",
    purpose: "Coding agents use the tools with shell commands. They do not install an MCP server.",
    steps: [
      { text: "Log in.", code: { lang: "bash", code: "python -m mcpgw.cli login alice --groups support" } },
      { text: "Show the servers that you can use.", code: { lang: "bash", code: "python -m mcpgw.cli mcp list" } },
      { text: "Find a tool with a search word.", code: { lang: "bash", code: 'python -m mcpgw.cli mcp search "cancel ride"' } },
      {
        text: "Call the tool. Use --fields to receive only the data that you need.",
        code: { lang: "bash", code: "python -m mcpgw.cli mcp call trips.get_trip --args '{\"trip_id\":\"t-42\"}' --fields status,driver.name" },
      },
      { text: "Use --out to write the result to a file.", code: { lang: "bash", code: "python -m mcpgw.cli mcp call users.search_users --args '{\"city\":\"Istanbul\"}' --out users.json" } },
    ],
  },
  {
    id: "monitor",
    tr: "/metrics ile metrikleri oku. Bir sonucun _meta alanındaki trace ID ile /debug/traces adresinden span'leri gör; Docker'da Jaeger'ı kullan.",
    title: "Monitor the gateway",
    purpose: "The gateway gives metrics for Prometheus and traces for OpenTelemetry.",
    steps: [
      { text: "Read the metrics.", code: { lang: "bash", code: "curl -s http://127.0.0.1:8080/metrics | grep mcpgw_" } },
      { text: "Find the trace ID in \"_meta\" of a tool result. The key is \"io.mcpgw/trace_id\"." },
      { text: "Read the spans of this trace.", code: { lang: "bash", code: "curl -s 'http://127.0.0.1:8080/debug/traces?trace_id=<trace-id>'" } },
      { text: "If you use Docker, open Jaeger at http://localhost:16686." },
    ],
    notes: ["Each audit log line also contains the trace ID."],
  },
]

function Notice({ kind, children }: { kind: "CAUTION" | "NOTE"; children: string }) {
  return (
    <div className={cn("flex gap-3 rounded-xl border px-3.5 py-2.5 text-[13px]", kind === "CAUTION" ? "border-warning/40 bg-warning/[0.08]" : "border-border bg-card")}>
      <span className={cn("shrink-0 font-mono text-[11px] font-bold tracking-wider", kind === "CAUTION" ? "text-warning" : "text-muted-foreground")}>{kind}:</span>
      <span>{children}</span>
    </div>
  )
}

function ProcedureCard({ p, index, open, onToggle }: { p: Procedure; index: number; open: boolean; onToggle: () => void }) {
  return (
    <div className="overflow-hidden rounded-2xl border border-border bg-card">
      <button onClick={onToggle} className="flex w-full items-center gap-3 px-4 py-3.5 text-left hover:bg-accent/50">
        <span className="self-start pt-0.5 font-mono text-[12px] text-muted-foreground">P{index + 1}</span>
        <span className="grid gap-0.5">
          <span className="text-[14.5px] font-semibold">{p.title}</span>
          <span className="text-[12.5px] leading-snug text-muted-foreground">
            <span className="mr-1.5 rounded bg-secondary px-1 py-px font-mono text-[10px] font-semibold">TR</span>
            {p.tr}
          </span>
        </span>
        <ChevronDown className={cn("ml-auto size-4 shrink-0 text-muted-foreground transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <div className="grid gap-3.5 border-t border-border px-4 py-4">
          <p className="text-[13.5px] text-muted-foreground">{p.purpose}</p>
          {p.requirements && (
            <div className="grid gap-1.5">
              <span className="font-mono text-[11px] font-bold tracking-wider text-muted-foreground">REQUIREMENTS</span>
              <ul className="grid gap-1 pl-4 text-[13.5px] [list-style:disc]">
                {p.requirements.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
          )}
          {p.cautions?.map((c) => (
            <Notice key={c} kind="CAUTION">
              {c}
            </Notice>
          ))}
          <div className="grid gap-1.5">
            <span className="font-mono text-[11px] font-bold tracking-wider text-muted-foreground">PROCEDURE</span>
            <ol className="grid gap-2.5">
              {p.steps.map((s, i) => (
                <li key={i} className="grid grid-cols-[28px_1fr] gap-2">
                  <span className="grid size-6 place-items-center rounded-full bg-secondary font-mono text-[11.5px] font-semibold">{i + 1}</span>
                  <div className="grid gap-2 pt-0.5">
                    <span className="text-[13.5px] leading-relaxed">{s.text}</span>
                    {s.code && <CodeBlock code={s.code.code} language={s.code.lang} accent="#FF5B24" showHeader={false} showLineNumbers={false} />}
                  </div>
                </li>
              ))}
            </ol>
          </div>
          {p.notes?.map((n) => (
            <Notice key={n} kind="NOTE">
              {n}
            </Notice>
          ))}
        </div>
      )}
    </div>
  )
}

export function SteGuide() {
  const [open, setOpen] = useState<string | null>(PROCEDURES[0].id)
  return (
    <div className="grid gap-3">
      <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground">
        <Badge tone="accent">ASD-STE100</Badge>
        ASD-STE100 yalnızca İngilizce için tanımlı bir kontrollü dil; prosedürler bu yüzden İngilizce, her birinin altında TR özeti var. Kurallar: her
        cümlede tek talimat, emir kipi, prosedür cümlesi en fazla 20 kelime, riskler adımdan önce (CAUTION).
      </div>
      {PROCEDURES.map((p, i) => (
        <ProcedureCard key={p.id} p={p} index={i} open={open === p.id} onToggle={() => setOpen(open === p.id ? null : p.id)} />
      ))}
    </div>
  )
}
