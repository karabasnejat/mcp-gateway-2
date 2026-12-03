// Kullanım kılavuzu, ASD-STE100 (Simplified Technical English) kurallarıyla:
//  - prosedür cümlesi ≤ 20 kelime, açıklayıcı cümle ≤ 25 kelime; her cümlede tek talimat, emir kipi
//  - onaylı fiiller (use, make sure, find, select, type, click, examine, wait ...)
//  - risk bildirimleri adımdan ÖNCE: CAUTION (veri/güvenlik riski), NOTE (ek bilgi)
// STE yalnızca İngilizce için tanımlı olduğundan prosedürler İngilizcedir; her birinin Türkçe özeti vardır.
import { useState } from "react"
import { ChevronDown, ChevronUp, TriangleAlert, Info } from "lucide-react"
import { CodeBlock } from "@/ui"

type Step = { text: string; code?: string; lang?: string }
type Procedure = { id: string; title: string; tr: string; purpose: string; requirements?: string[]; cautions?: string[]; steps: Step[]; notes?: string[] }

const PROCEDURES: Procedure[] = [
  {
    id: "start", title: "Start the system",
    tr: "Paketleri kur, arayüzü derle, tüm servisleri seed verisiyle başlat ve http://127.0.0.1:8002/ui adresini aç. --fresh registry veritabanını siler.",
    purpose: "This procedure starts the registry, the gateway, Muttley, the crawler, the identity provider and the mock services.",
    requirements: ["Python 3.12 with a virtual environment.", "Node.js 20 or higher."],
    steps: [
      { text: "Open a PowerShell terminal in the project folder." },
      { text: "Install the Python packages.", code: "& $py -m pip install -r requirements.txt", lang: "powershell" },
      { text: "Build the user interface.", code: "cd ui; npm install; npm run build; cd ..", lang: "powershell" },
      { text: "Start all services with the seed data.", code: "powershell -ExecutionPolicy Bypass -File .\\start.ps1", lang: "powershell" },
      { text: "Make sure that the terminal shows the text \"Gateway: http://127.0.0.1:8080\"." },
      { text: "Open http://127.0.0.1:8002/ui in a web browser." },
    ],
    notes: ["Use the -Keep option to keep the registry data. Without -Keep, the script deletes the registry database."],
  },
  {
    id: "identity", title: "Select an identity",
    tr: "Sağ üstteki kimlik düğmesiyle bir demo kimliği seç. Yetkiyi arayüz değil, backend token'daki gruplar belirler.",
    purpose: "This procedure selects the person or the agent that the portal uses for all requests.",
    steps: [
      { text: "Click the identity button in the top right corner." },
      { text: "Select \"Customer Developer\" to make changes." },
      { text: "Select \"Customer Owner\" to approve changes." },
      { text: "Select \"Platform Admin\" to give applications access to tools." },
    ],
    notes: ["The mock identity provider gives a token for each identity. The backend examines the groups in the token."],
  },
  {
    id: "change", title: "Change a tool and publish the change",
    tr: "Maker aracı açar ya da JSON editöründe düzenler ve talep açar. Sahip ekipten başka bir kişi diff'i inceler ve onaylar. Gateway yeni release'i restart olmadan alır.",
    purpose: "This procedure takes a change from the draft to the live gateway with two people.",
    cautions: ["Do not approve a change that you did not examine. The diff shows the exact data that goes live."],
    steps: [
      { text: "Select the identity \"Customer Developer\"." },
      { text: "Open \"Katalog\" and then \"Araç kataloğu\"." },
      { text: "Click \"İncele\" on the tool get_customer_profile." },
      { text: "Change the description in the JSON editor and click \"Taslağa kaydet\"." },
      { text: "Click \"Talep aç\". The status of the tool changes to \"Onay bekliyor\"." },
      { text: "Select the identity \"Customer Owner\"." },
      { text: "Open \"Yönetişim\" and then \"Onay merkezi\"." },
      { text: "Examine the diff and click \"Onayla ve yayınla\"." },
      { text: "Wait two seconds. Make sure that the status of the tool is \"Yayında\"." },
    ],
    notes: ["The author of a request cannot approve it. A platform admin cannot approve it either."],
  },
  {
    id: "grant", title: "Give an application access to a tool",
    tr: "Platform yöneticisi Erişim yönetiminde uygulama x araç kutusunu işaretler. Varsayılan kapalıdır; iptal bir sonraki çağrıda etkilidir.",
    purpose: "This procedure lets an agent application use a published tool.",
    steps: [
      { text: "Select the identity \"Platform Admin\"." },
      { text: "Open \"Yönetişim\" and then \"Erişim yönetimi\"." },
      { text: "Find the row of the tool and the column of the application." },
      { text: "Select the checkbox." },
    ],
    notes: ["Clear the checkbox to remove the access. The gateway refuses the next call of the application."],
  },
  {
    id: "call", title: "Call a tool as an agent",
    tr: "Playground'da bir agent kimliği ve araç seç, gönder. Yürütme izi her katmanın kararını gösterir.",
    purpose: "This procedure sends a real MCP request through the gateway and shows each security layer.",
    steps: [
      { text: "Open \"Çalışma zamanı\" and then \"Playground\"." },
      { text: "Select the identity \"GenAI Studio agent\"." },
      { text: "Select the server customer-management and the tool get_customer_profile." },
      { text: "Click \"tools/call gönder\"." },
      { text: "Examine the trace. Make sure that the DLP step masks the national ID." },
      { text: "Select the identity \"Other Team agent\" and send the request again. Make sure that the gateway refuses it." },
    ],
  },
  {
    id: "connect", title: "Connect Claude Code to the gateway",
    tr: "Tek bir sunucuyu ya da tüm erişebildiklerini tek /omni/mcp endpoint'iyle ekle. Token'ı paylaşılan bir dosyaya koyma.",
    purpose: "This procedure gives a coding agent access to tools through the gateway.",
    cautions: ["Do not put a token in a shared file. A token gives the same access as the identity."],
    steps: [
      { text: "Get a token for an agent identity.", code: "TOKEN=$(python scripts/get_token.py --persona studio.agent)", lang: "bash" },
      { text: "Add the Omni MCP endpoint.", code: 'claude mcp add --transport http mcp-omni http://127.0.0.1:8080/omni/mcp \\\n  --header "Authorization: Bearer $TOKEN"', lang: "bash" },
      { text: "Ask a question. For example: \"Show the credit history of customer C001.\"" },
    ],
  },
  {
    id: "aifx", title: "Use tools from the shell with aifx",
    tr: "aifx MCP kurmadan araçları kabuktan çağırır; çıktı dosyaya yazılır ve grep'lenir.",
    purpose: "This procedure uses Code Mode. The agent writes the results to files and searches the files.",
    steps: [
      { text: "Log in with an agent identity.", code: "python -m mcpgw.aifx login x --persona credit.agent", lang: "bash" },
      { text: "Find the tools for a task.", code: 'python -m mcpgw.aifx mcp search "credit history"', lang: "bash" },
      { text: "Call a tool and write only some fields to a file.", code: 'python -m mcpgw.aifx mcp call credit-management.get_credit_history \\\n  --args \'{"customerId":"C001"}\' --fields customerName,records[].loanId --out credit.json', lang: "bash" },
    ],
  },
  {
    id: "native", title: "Add a native MCP server with MCPFx",
    tr: "Sunucuyu MCPFx ile yaz; heartbeat metriği yayar. AutoCrawler bulur, araçlar kapalı gelir; sahip ekip açar ve talep açar.",
    purpose: "This procedure makes a team's own MCP server available through the gateway.",
    steps: [
      { text: "Write the tools with MCPFxService. Use mocks/document_native/server.py as an example." },
      { text: "Start the server. MCPFx sends a heartbeat metric every five seconds." },
      { text: "Open \"Otomatik keşif\" and click \"Şimdi tara\"." },
      { text: "Make sure that the server shows in the heartbeat table and in the server registry." },
      { text: "Enable the tools and open a change request." },
    ],
    notes: ["Discovery does not make a tool available. All discovered tools start disabled."],
  },
  {
    id: "emergency", title: "Remove a server from the live gateway immediately",
    tr: "Acil durumda sahip (mcp-owner) ya da platform yöneticisi sunucuyu canlıdan hemen çıkarır. Geri açmak normal onay akışıyla olur.",
    purpose: "This procedure stops all calls to one server without the four-eyes review.",
    cautions: ["All agents lose access to the server immediately. Tell the owner team before you do this procedure."],
    steps: [
      { text: "Open \"Katalog\" and then \"Sunucu kaydı\"." },
      { text: "Click \"Ayrıntılar\" on the server card." },
      { text: "Type the reason and click \"Acil kapat\"." },
      { text: "Make sure that the audit trail shows EMERGENCY_DISABLE." },
    ],
  },
]

export function Guide() {
  const [open, setOpen] = useState<string>("start")
  return (
    <div className="stack">
      {PROCEDURES.map((p, i) => (
        <div className="card" key={p.id}>
          <button className="card-head" style={{ width: "100%", border: 0, background: "none", padding: 0, textAlign: "left", marginBottom: open === p.id ? 14 : 0 }}
            onClick={() => setOpen(open === p.id ? "" : p.id)}>
            <div>
              <span className="step-num">PROCEDURE {String(i + 1).padStart(2, "0")}</span>
              <h2>{p.title}</h2>
              <p>{p.tr}</p>
            </div>
            {open === p.id ? <ChevronUp /> : <ChevronDown />}
          </button>
          {open === p.id && (
            <div className="stack" style={{ gap: 12 }}>
              <p style={{ margin: 0 }}>{p.purpose}</p>
              {p.requirements && <div><div className="group-label">Requirements</div><ul style={{ margin: 0 }}>{p.requirements.map((r) => <li key={r}>{r}</li>)}</ul></div>}
              {p.cautions?.map((c) => (
                <div key={c} className="trace-step err" style={{ gridTemplateColumns: "24px 1fr" }}><TriangleAlert size={16} /><span><b>CAUTION: </b>{c}</span></div>
              ))}
              <ol style={{ margin: 0, paddingLeft: 22, display: "grid", gap: 8 }}>
                {p.steps.map((s) => (
                  <li key={s.text}>{s.text}{s.code && <div style={{ marginTop: 6 }}><CodeBlock title={s.lang} code={s.code} /></div>}</li>
                ))}
              </ol>
              {p.notes?.map((n) => (
                <div key={n} className="trace-step skip" style={{ gridTemplateColumns: "24px 1fr" }}><Info size={16} /><span><b>NOTE: </b>{n}</span></div>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  )
}
