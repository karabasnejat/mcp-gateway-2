// Mimari sekmesinin içeriği: bileşenler, Uber karşılıkları, akışlar. Görsel kod ayrı dosyalarda.

export type NodeId =
  | "agent" | "cli" | "ui"
  | "gateway" | "omni"
  | "registry" | "crawler" | "idp" | "sources"
  | "users" | "trips" | "logs" | "issues"
  | "metrics" | "traces"

export type NodeInfo = {
  title: string
  subtitle: string
  what: string
  uber: string
  code: string[]
  example?: { lang: string; code: string }
}

export const NODES: Record<NodeId, NodeInfo> = {
  agent: {
    title: "Claude Code / AI ajanı",
    subtitle: "MCP istemcisi",
    what: "Streamable HTTP ile gateway'e bağlanır. Her istekte IdP'den alınmış Bearer token taşır. Agent bir kullanıcı adına çalışıyorsa token'da obo (on-behalf-of) alanı bulunur.",
    uber: "Uber'in iç ajanları ve kodlama ajanları.",
    code: ["mcpgw/gateway/app.py"],
    example: { lang: "bash", code: 'claude mcp add --transport http trips http://127.0.0.1:8080/trips/mcp \\\n  --header "Authorization: Bearer $TOKEN"' },
  },
  cli: {
    title: "gw CLI",
    subtitle: "Code Mode",
    what: "Kodlama ajanları MCP sunucusu kurmadan araçları kabuk komutlarıyla kullanır. Tüm çağrılar Omni MCP üzerinden gider; çıktı dosyaya yazılıp grep'lenebilir.",
    uber: "aifx mcp list / search / call (Code Mode).",
    code: ["mcpgw/cli.py"],
    example: { lang: "bash", code: "python -m mcpgw.cli mcp call trips.get_trip \\\n  --args '{\"trip_id\":\"t-42\"}' --fields status,driver.name --out trip.json" },
  },
  ui: {
    title: "Yönetim UI",
    subtitle: "/ui · Rare UI",
    what: "Sahip ekiplerin katalogu yönettiği, release önerip onayladığı, yeni MCP sunucusu kaydettiği arayüz. Yetkiler token'daki gruplara göre açılır.",
    uber: "MCP Registry UI ve MCP tool UI (yazıdaki Şekil 3 ve 4).",
    code: ["ui/src/App.tsx", "ui/src/views/*"],
  },
  gateway: {
    title: "MCP Gateway",
    subtitle: "data plane · :8080",
    what: "Her açık sunucu için /{server}/mcp sanal endpoint'i sunar. İstek sırasıyla kimlik doğrulama, ABAC, rate limit, handler, projection ve redaction katmanlarından geçer. Config'i 2 sn'de bir registry'den çeker, restart gerekmez.",
    uber: "Proxy Gateway (data plane): MCP çağrısını HTTP, gRPC ve TChannel'a çevirir.",
    code: ["mcpgw/gateway/protocol.py", "mcpgw/gateway/handlers/", "mcpgw/gateway/config_sync.py"],
    example: { lang: "bash", code: 'curl -s http://127.0.0.1:8080/users/mcp -H "Authorization: Bearer $TOKEN" \\\n  -H "content-type: application/json" \\\n  -d \'{"jsonrpc":"2.0","id":1,"method":"tools/list"}\'' },
  },
  omni: {
    title: "Omni MCP",
    subtitle: "/omni/mcp",
    what: "Tüm sunucular için tek endpoint. Yalnızca 4 araç sunar; ajan önce arar, sonra ihtiyacı olan aracın şemasını alır. Keşif yalnızca çağıranın erişebildiği sunucuları gösterir.",
    uber: "Omni MCP: discover_server, discover_tools, get_tool_schema, invoke_tool.",
    code: ["mcpgw/gateway/omni.py"],
    example: { lang: "json", code: '{"name": "invoke_tool", "arguments": {\n  "server": "trips", "tool": "get_trip",\n  "arguments": {"trip_id": "t-42", "_fields": ["status", "driver.name"]}\n}}' },
  },
  registry: {
    title: "MCP Registry",
    subtitle: "control plane · :8002",
    what: "Sunucu ve araç kataloğunun tek doğru kaynağı. Tablolar draft'tır; canlıya yalnızca dört göz onaylı, değişmez release'ler çıkar. Yazma yetkisi rol ve sahip ekibe göre verilir.",
    uber: "MCP Registry: keşif, sahiplik ve açma/kapama için tek kaynak; sahip onaylı config diff'leri ve rollback.",
    code: ["mcpgw/registry/app.py", "mcpgw/registry/releases.py", "mcpgw/registry/authz.py"],
    example: { lang: "bash", code: "curl -s http://127.0.0.1:8002/v1/changes   # draft ile canlı release arasındaki diff" },
  },
  crawler: {
    title: "Crawler",
    subtitle: "30 sn'de bir",
    what: "IDL kataloğunu, heartbeat'leri ve elle kaydedilen sunucuları tarar. Proto ve OpenAPI'yi araç şemasına çevirir, açıklamayı LLM ile zenginleştirir, yeni araçları KAPALI yazar.",
    uber: "AutoCrawler (Cadence workflow): IDL'den araç üretir, LLM ile açıklama yazar, araçları kapalı kaydeder.",
    code: ["mcpgw/crawler/job.py", "mcpgw/crawler/proto_source.py", "mcpgw/crawler/enrich.py"],
  },
  idp: {
    title: "Mock IdP",
    subtitle: ":8001",
    what: "JWT verir, JWKS yayınlar ve RFC 8693 token exchange yapar. 3P çağrılarında iç token dışarı çıkmaz; yalnızca o servisin audience'ı için kısa ömürlü token alınır.",
    uber: "Uber kimlik altyapısı ve 3P servisindeki token değişimi.",
    code: ["mcpgw/idp/app.py", "mcpgw/common/token_exchange.py"],
  },
  sources: {
    title: "Keşif kaynakları",
    subtitle: "IDL · heartbeat · kayıt",
    what: "idl/catalog.yaml (proto ve OpenAPI), native sunucuların heartbeat'i (mcp-registrar rolüyle) ve UI'dan elle kayıt.",
    uber: "IDL registry ve servis sinyalleri; MCPFx sunucularının heartbeat metriği.",
    code: ["idl/catalog.yaml", "idl/proto/", "mocks/logs_native/server.py"],
  },
  users: {
    title: "users-http",
    subtitle: "REST · OpenAPI",
    what: "MCP'den habersiz REST servisi. Gateway argümanları path, query ve body'ye eşler; kimliği x-caller-* header'ları ile taşır.",
    uber: "HTTP arkasındaki mevcut API'ler.",
    code: ["mocks/users_http/app.py", "mcpgw/gateway/handlers/http.py"],
  },
  trips: {
    title: "trips-grpc",
    subtitle: "gRPC · protobuf",
    what: "Kod üretmeden çağrılır: crawler descriptor set'i registry'ye koyar, gateway runtime'da mesaj sınıfı kurar. JSON ⇄ protobuf çevirisi protobuf JSON standardına uyar.",
    uber: "IDL (Protobuf/Thrift) tabanlı servisler; Muttley üzerinden çağrı.",
    code: ["mocks/trips_grpc/server.py", "mcpgw/gateway/handlers/grpc.py"],
  },
  logs: {
    title: "logs-native",
    subtitle: "native MCP",
    what: "Ekibin kendi MCP sunucusu. Heartbeat gönderir; gateway şeffaf proxy olur ama araç listesi registry'den gelir, böylece policy ve onay kuralları geçerli kalır.",
    uber: "MCPFx ile yazılmış native MCP sunucuları; sanal proxy sunucu.",
    code: ["mocks/logs_native/server.py", "mcpgw/gateway/handlers/native_proxy.py"],
  },
  issues: {
    title: "issues-3p",
    subtitle: "3. parti MCP",
    what: "Yalnızca aud=jira token'ı kabul eder. Agent bir kullanıcı adına çalışıyorsa sub son kullanıcıdır, aracılar act zincirindedir.",
    uber: "Jira, Google gibi 3P MCP sunucuları; token relay ve exchange.",
    code: ["mocks/jira_3p/server.py", "mcpgw/gateway/handlers/thirdparty.py"],
  },
  metrics: {
    title: "Prometheus",
    subtitle: "/metrics",
    what: "Çağrı sayısı (ok/error/denied/rate_limited), gecikme histogramı, maskelenen PII sayısı, reddedilen token ve canlı release numarası.",
    uber: "Built-in observability.",
    code: ["mcpgw/gateway/telemetry.py"],
    example: { lang: "bash", code: "curl -s http://127.0.0.1:8080/metrics | grep mcpgw_tool_calls_total" },
  },
  traces: {
    title: "OpenTelemetry · Jaeger",
    subtitle: "traceparent",
    what: "HTTP isteği → mcp.tools/call → upstream.<kind> span zinciri. traceparent upstream'e taşınır, her cevapta _meta.io.mcpgw/trace_id bulunur, audit log satırları da trace_id taşır.",
    uber: "Built-in observability.",
    code: ["mcpgw/gateway/telemetry.py"],
    example: { lang: "bash", code: "curl -s 'http://127.0.0.1:8080/debug/traces?trace_id=<id>'" },
  },
}

export const PIPELINE = [
  { name: "AuthN", file: "auth.py", text: "JWT imzası JWKS ile doğrulanır; human, service ya da agent olarak sınıflanır.", sample: "401 · missing bearer token" },
  { name: "ABAC", file: "policy.py", text: "Önce deny, sonra allow kuralları. Allow listesi yoksa yalnızca sahip ekip.", sample: "denied by rule [actor_types=['agent']]" },
  { name: "Rate limit", file: "ratelimit.py", text: "Çağıran + sunucu (ya da araç) başına token bucket.", sample: "rate limit exceeded (60/min); retry after 0.9s" },
  { name: "Handler", file: "handlers/", text: "REST, gRPC, native MCP ya da 3P'ye çeviri. Kimlik ve traceparent upstream'e gider.", sample: "upstream.grpc 4.1 ms" },
  { name: "Projection", file: "projection.py", text: "_fields verildiyse cevap yalnızca istenen alanlara kırpılır.", sample: "bytes 1412 → 96" },
  { name: "Redaction", file: "redact.py", text: "E-posta, telefon, IBAN, kart, TCKN maskelenir; muaf gruplar ham veriyi görür.", sample: '"phone": "[REDACTED:phone]"' },
  { name: "Telemetri", file: "telemetry.py", text: "Prometheus metriği, OTel span'i ve trace_id'li audit log satırı yazılır.", sample: '{"outcome":"ok","trace_id":"0bd9…"}' },
]

export const LIFECYCLE = [
  { name: "Keşif", who: "crawler", text: "IDL, heartbeat ya da kayıt; araçlar KAPALI yazılır." },
  { name: "Draft", who: "sahip ekip", text: "Aç/kapat, açıklama, erişim politikası. Canlıyı etkilemez." },
  { name: "Öneri", who: "sahip ekip", text: "Diff dondurulur; incelenen şey tam olarak yayınlanacak şeydir." },
  { name: "Onay", who: "aynı ekipten 2. kişi", text: "Dört göz. Base değiştiyse öneri eskir (409)." },
  { name: "Yayın", who: "registry", text: "Değişmez release; ETag = release numarası." },
  { name: "Senkron", who: "gateway", text: "≤2 sn içinde restart olmadan uygulanır. Sorun varsa rollback." },
]

export const UBER_MAP: [string, string, string][] = [
  ["MCP Registry (control plane)", "Registry: katalog, sahiplik, draft → release", "mcpgw/registry"],
  ["Proxy Gateway (data plane)", "Gateway: /{server}/mcp sanal sunucuları", "mcpgw/gateway"],
  ["AutoCrawler (Cadence cron)", "Crawler döngüsü (30 sn)", "mcpgw/crawler/job.py"],
  ["IDL → JSON-RPC şema + LLM açıklama", "proto/OpenAPI → JSON Schema, Claude ile açıklama", "proto_source.py, enrich.py"],
  ["Discovery ≠ exposure (kapalı başlar)", "Yeni sunucu/araç enabled=false", "registry/db.py"],
  ["Owner-approved config diff, rollback", "Release önerisi, 4 göz onayı, rollback", "registry/releases.py"],
  ["MCPFx heartbeat + virtual proxy", "Heartbeat → listTools → native proxy", "handlers/native_proxy.py"],
  ["Muttley (service mesh)", "Kimlik header/metadata + traceparent", "auth.py, handlers/*"],
  ["Access Control System, charter policy", "ABAC policy-as-code, varsayılan kapalı", "policy.py, policies/*.yaml"],
  ["PII redaction", "Alan adı + desen tabanlı maskeleme", "redact.py"],
  ["3P token relay / exchange", "RFC 8693 token exchange, act zinciri", "thirdparty.py, idp/app.py"],
  ["Omni MCP", "/omni/mcp, 4 meta araç", "gateway/omni.py"],
  ["Response Projection", "_fields parametresi", "gateway/projection.py"],
  ["Code Mode (aifx CLI)", "gw CLI", "mcpgw/cli.py"],
  ["Built-in observability", "Prometheus + OpenTelemetry", "gateway/telemetry.py"],
]
