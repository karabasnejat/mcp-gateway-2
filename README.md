# Akbank MCP Gateway POC

Uber'in [Designing MCP Gateway](https://www.uber.com/us/en/blog/designing-mcp-gateway/) yazısındaki mimarinin
**mock'lanmış birebir karşılığı**. REST, gRPC, Thrift/TChannel, ekiplerin kendi MCP sunucularını (MCPFx) ve
3. parti MCP sunucularını **hiç değiştirmeden**, tek bir güvenlik ve yönetişim katmanının arkasında MCP aracı
olarak sunar. Senaryo Akbank'a uyarlanmıştır (Customer / Credit / Knowledge Platform ekipleri; GenAI Studio,
AkbankGPT ve Credit Agent uygulamaları); Uber'in referans örnekleri (trips, users, logs, Jira) de yanında durur.

Yönetim portalı, Akbank CodeWiki konsept tasarımının bileşenleriyle yazılmıştır. Tüm müşteri verileri sentetiktir.
Bağımsız bir tasarım çalışmasıdır; resmî Akbank ürünü değildir.

```
 GenAI Studio · AkbankGPT · Credit Agent · Claude Code / aifx
        │  JWT (sub, actor_type, groups, app, obo)
        ▼
 ┌─ DATA PLANE · Proxy Gateway ─────────────────────────────────────────────────────────┐
 │  POST /{server}/mcp (sanal sunucular)   ·   POST /omni/mcp (artımlı keşif)             │
 │  1 Kimlik → 2 ABAC charter policy + uygulama grant'i (canlı, fail-closed)             │
 │  → 3 rate limit + şema → 4 handler → 5 projection (_fields) + DLP → 6 metrik/trace/audit│
 └──────┬──────────────────────────────┬───────────────────────────────┬────────────────┘
        │ http · grpc · tchannel        │ native (MCPFx)                 │ thirdparty
        ▼                               ▼                                ▼
   Muttley (service mesh)          MCP proxy                     RFC 8693 token exchange
   servis adı → adres                                            + MCP proxy
   ├─ customer-management (REST)    document-management, logs      issues (mock Jira)
   ├─ credit-management (Thrift/TChannel)
   ├─ users (REST), trips (gRPC)
        ▲ snapshot (ETag, 2 sn)        ▲ heartbeat metriği
 ┌─ CONTROL PLANE ───────────────────────────────────────────────────────────────────────┐
 │  MCP Registry: taslak → değişiklik talebi → maker/checker onayı → değişmez release     │
 │  AutoCrawler (Cadence workflow, cron + 'Scan now'): IDL registry (proto, thrift,       │
 │  OpenAPI) + MCPFx heartbeat + elle kayıt → LLM ile açıklama → araçlar KAPALI yazılır    │
 │  Access Management: uygulama × araç grant'leri · Audit · Yönetim portalı (/ui)          │
 └───────────────────────────────────────────────────────────────────────────────────────┘
```

## Uber ↔ POC eşlemesi

| Uber | Bu POC | Kapsam |
|---|---|---|
| MCP Registry + Gateway Dashboard | `mcpgw/registry` + `/ui` portalı | Kayıt, tier, sahiplik, diff, maker/checker, rollback, acil kapatma |
| Proxy Gateway, virtual MCP servers | `mcpgw/gateway`, `/{server}/mcp` | Stateless Streamable HTTP, restart'sız config |
| AutoCrawler (Cadence) | `mcpgw/crawler` + `cadence.py` | Workflow/activity olay geçmişi, retry, cron + sinyal |
| IDL Registry (Protobuf, Thrift) | `idl/` + `catalog.yaml` | proto (protoc), Thrift (kendi ayrıştırıcı), OpenAPI |
| Muttley | `mcpgw/muttley` | HTTP, gRPC (ham bayt) ve TChannel yönlendirme |
| TChannel + Thrift | `mcpgw/common/thrift.py`, `handlers/tchannel.py` | Thrift binary + TChannel çerçeve (init, call req/res, error) |
| MCPFx + heartbeat metric | `mcpgw/mcpfx.py` | Heartbeat metriği + `/metrics`; kendini kaydettirmez |
| Access Control System (ABAC) | `policy.py` + uygulama grant'leri | Charter + tool override, app grant, fail-closed |
| Omni MCP | `/omni/mcp` | 4 meta araç, erişime göre filtreli |
| Response Projection | `_fields` | Nested path ve liste (`items[].id`) |
| aifx Code Mode | `python -m mcpgw.aifx` | `mcp list / search / schema / call`, `--fields`, `--out` |
| Third-party MCP (Jira, Google) | `issues` + RFC 8693 | Token exchange, `act` zinciri |

## Çalıştırma

### Lokal (Windows, PowerShell)

> Proje yolu çok uzunsa Windows pip kurulumunu reddeder (WinError 206). Venv'i kısa bir yola koyun.

```powershell
python -m venv C:\Users\$env:USERNAME\.venvs\mcpgw-poc
$py = "C:\Users\$env:USERNAME\.venvs\mcpgw-poc\Scripts\python.exe"
& $py -m pip install -r requirements.txt
cd ui; npm install; npm run build; cd ..           # yönetim portalı (Node 20+)
powershell -ExecutionPolicy Bypass -File .\start.ps1   # 13 servis + crawler + seed (registry DB sıfırlanır)
powershell -ExecutionPolicy Bypass -File .\start.ps1 -Keep   # registry verisini koru
```

Başka bir terminalde uçtan uca test (`scripts/e2e.py`, 44 bölümde **194 kontrol**: Uber referans akışları +
Muttley, Thrift/TChannel, MCPFx, uygulama grant'leri, maker/checker, Tool Builder, acil kapatma, Cadence, audit, aifx,
ekiplerin kendi servislerini kaydetmesi, erişim talepleri ve kaydı silme):

```powershell
$env:PYTHONPATH = (Get-Location).Path
& $py scripts\e2e.py
```

Portal: **http://127.0.0.1:8002/ui** · Portal geliştirme: `cd ui; npm run dev` (API'yi registry'ye proxy'ler).

### Docker

```powershell
docker compose up --build      # + Jaeger (http://localhost:16686) ve Prometheus (http://localhost:9090)
```

## Demo senaryosu: bir ekip servisini kaydedip yayına alır

İki ekibin servisi çalışıyor ama gateway'e **kayıtlı değil**; demoda onları sen kaydedersin:

| Ekip | Servis | Tür | Adres |
|---|---|---|---|
| Kart Platformu (`cards-team`) | `cards-service`: kartlar, işlemler, kart bloke | REST + OpenAPI | `http://127.0.0.1:8105` |
| Hazine & Piyasalar (`treasury-team`) | `fx-markets`: döviz ve mevduat faizleri | native MCP (heartbeat yok) | `http://127.0.0.1:8204/mcp` |

1. **Ece Demir** (`cards.dev`) olarak giriş yap. Panodaki "yayına giden yol" listesinden **Kaydet**: REST servisi,
   ad `cards-service`, adres `http://127.0.0.1:8105`, "kayıtlı uygulamalar da kullanabilsin" işaretli.
2. **Şimdi tara**: AutoCrawler (Cadence workflow) OpenAPI'den 4 aracı bulur; hepsi kapalıdır.
3. Araç kataloğunda `list_cards`, `get_card`, `list_card_transactions`'ı aç (`block_card` kapalı kalsın), panodan
   **Sunucuyu taslakta aç**, Onay merkezinden **Talep aç**. Ece kendi talebini onaylayamaz.
4. **Kerem Aydın** (`cards.owner`) olarak gir: zil ve panoda bekleyen talep görünür; diff'i inceleyip **onayla**.
   Gateway yeni sürümü restart olmadan alır, Muttley yeni servisi registry'den öğrenir.
5. **Deniz Arslan** (`studio.lead`, GenAI Studio ürün sahibi) olarak gir: **Erişim iste** → GenAI Studio,
   `cards-service`, `list_cards`, gerekçe.
6. **Elif Şahin** (`platform.admin`) olarak gir: panodaki "kararını bekleyen erişim talepleri"nden **onayla**.
7. Playground'da **GenAI Studio agent** ile `cards-service.list_cards` (`C001`) çağır: yürütme izinde kimlik → ABAC →
   canlı grant → Muttley → DLP (kart numaraları `[REDACTED:card]`) → audit.

Hazine ekibi için aynısı: **Selin Koç** (`treasury.dev`) "Native MCP sunucusu" ile `fx-markets`'i kaydeder,
**Onur Polat** (`treasury.owner`) onaylar. Bir sunucu taslakta kapatılıp bu değişiklik yayınlandıktan sonra
ekip **Kaydı sil** ile kaldırabilir; demo tekrar oynanabilir.

## Giriş, roller ve panolar

Landing sayfası oturum açmadan görünür; portalın geri kalanı giriş ister. Giriş ekranı kurumsal SSO'yu taklit eder
(parola yok; mock IdP seçilen kişiye imzalı JWT verir). Girişten sonra rolüne göre bir pano açılır:

| Pano | Kim | İçerik |
|---|---|---|
| Platform yöneticisi | `platform.admin` (Elif Şahin) | KPI'lar, kararını bekleyen erişim talepleri, ekipler ve üyeleri, bileşen sağlığı, son işlemler, acil kapatma |
| Servis ekibi | geliştirici ve servis sahipleri | Ekibin sunucuları, 6 adımlı "yayına giden yol", onayını bekleyen / açık talepler, çağrı sayıları |
| Uygulama sahibi | `studio.lead` (Deniz Arslan) | Uygulamalar ve izinleri, erişim talebi formu, taleplerin durumu, agent'ların en çok kullandığı araçlar |

| Kişi (kurgusal) | Kullanıcı | Ekip | Rol |
|---|---|---|---|
| Elif Şahin | `platform.admin` | AI Platform | Platform yöneticisi. Erişim taleplerine karar verir, uygulama kaydeder, acil kapatır. **Sahip onayını atlayamaz.** |
| Burak Yıldız / Ayşe Kara | `customer.dev` / `customer.owner` | Customer Platform | maker / checker |
| Can Öztürk / Zehra Aksoy | `credit.dev` / `credit.owner` | Credit Platform | maker / checker |
| Murat Çelik | `knowledge.owner` | Knowledge Platform | checker |
| Ece Demir / Kerem Aydın | `cards.dev` / `cards.owner` | Kart Platformu | maker / checker (servis henüz kayıtsız) |
| Selin Koç / Onur Polat | `treasury.dev` / `treasury.owner` | Hazine & Piyasalar | maker / checker (servis henüz kayıtsız) |
| Deniz Arslan | `studio.lead` | GenAI Studio | Uygulama sahibi: GenAI Studio ve AkbankGPT için erişim talep eder |

Agent kimlikleri (`studio.agent`, `gpt.agent`, `credit.agent`, `other.agent`) makine kimlikleridir; girişte değil
Playground, Omni MCP ve `aifx`'te kullanılır. Maker grupları `<ekip>, mcp-developer, mcp-registrar`, checker grupları
`<ekip>, mcp-owner` şeklindedir (`mcpgw/common/personas.py`).

- **Erişim talepleri:** uygulamanın sahip ekibi talep eder (`POST /v1/access/requests`), platform yöneticisi onaylar ya da
  reddeder; talep eden kendi talebine karar veremez. Onayda grant oluşur ve hemen etkilidir.
- **Yaşam döngüsü:** keşfedildi (kapalı) → taslak → talep (diff dondurulur) → onay (dört göz) → yayında → grant → çağrı.
  Talebin tabanı değiştiyse onay `409 stale` döner. Rollback da başka bir sahibin onayladığı bir taleptir.
- **Acil kapatma:** sahip (mcp-owner) ya da platform yöneticisi sunucuyu canlıdan hemen çıkarır (`kind=emergency`).
  Yeniden açmak normal talep/onay akışıyla olur.
- **Grant'ler:** release beklemez; gateway her `tools/call`'da registry'ye canlı sorar (`POST /v1/access/check`),
  registry'ye ulaşamazsa reddeder. Grant geri alınınca **bir sonraki çağrı** reddedilir; `tools/list` 2 sn içinde güncellenir.
- **Varsayılan kapalı:** elle kaydedilen sunucunun politikası "yalnızca sahip ekip" olarak başlar; politika tamamen
  silinse bile gateway allow listesi olmayan sunucuyu yalnızca `owner_team` üyelerine açar.

## Yönetim portalı

`ui/` altında React + Vite; görsel dil Akbank CodeWiki konsept tasarımından (marka kırmızısı, Campton/Manrope,
IBM Plex Mono, utility bar, kırmızı hızlı bağlantı bandı, kart ızgarası, sekme satırları, diyaloglar, kod blokları).
Tailwind ya da harici bileşen kütüphanesi yok; tasarım token'ları `ui/src/styles.css` içinde.

| Bölüm | Sayfa | İçerik |
|---|---|---|
| Landing / Giriş | | Oturumsuz tanıtım sayfası, kurumsal SSO taklidi ve ekiplere göre gruplanmış demo kullanıcıları |
| Panom | | Role göre pano (yukarıdaki tablo); diğer kullanıcılar için platform özeti |
| Katalog | Sunucu kaydı | Sunucu kartları (protokol, tier, kaynak, IDL hash, uygulama sayısı), araçlar, ABAC politika editörü, bağlan komutları, acil kapatma, kayıt sihirbazı (REST/OpenAPI, native MCP, 3P), kaydı silme |
| | Araç kataloğu | Durumlar (yayında / taslak / onay bekliyor / kapalı), Uber Figure 4 tarzı araç yapılandırma JSON editörü |
| | Otomatik keşif | Cadence workflow çalıştırmaları ve olay geçmişi, "Şimdi tara" sinyali, MCPFx heartbeat tablosu, OpenAPI'den aday araç içe aktarma |
| | Araç oluşturucu | REST operasyonu → MCP aracı (canlı önizleme) |
| Yönetişim | Onay merkezi | Talep açma, onay kuyruğu (yan yana diff), yayın geçmişi, "buna dön" |
| | Erişim yönetimi | Erişim talepleri (karar), uygulama kartları, uygulama × araç matrisi (sunucu geneli `*` dahil) |
| | Denetim & güvenlik | Güvenlik kontrolleri, kontrol düzlemi denetim kaydı, reddedilen çağrılar |
| Çalışma zamanı | Playground | Seçilen kimlikle gerçek JSON-RPC; katman katman yürütme izi (audit + OpenTelemetry span'leri) |
| | Omni MCP | discover_servers → discover_tools → get_tool_schema → invoke_tool sihirbazı, bağlam boyutu karşılaştırması |
| | Gözlemlenebilirlik | Sonuç dağılımı, p50/p95, maskelenen PII, araç bazında trafik, Muttley yönlendirme tablosu, son çağrılar |
| Mimari | Mimari | Tıklanabilir bileşen haritası, 6 katmanlı veri düzlemi, Uber ↔ POC eşlemesi, yaşam döngüsü |
| | Kullanım kılavuzu | ASD-STE100 formatında 9 prosedür (Türkçe özetli) |

> `POST /v1/dev/token`, `/v1/personas` ve `/v1/playground/rpc` yalnızca geliştirme içindir.
> `REGISTRY_DEV_LOGIN=false` ile kapanır; gerçek kurulumda SSO kullanılır.

## Omni MCP, projection ve aifx

```powershell
$tok = python scripts\get_token.py --persona studio.agent
claude mcp add --transport http mcp-omni http://127.0.0.1:8080/omni/mcp --header "Authorization: Bearer $tok"

& $py -m mcpgw.aifx login x --persona credit.agent
& $py -m mcpgw.aifx mcp search "credit history"
& $py -m mcpgw.aifx mcp call credit-management.get_credit_history --args '{"customerId":"C001"}' `
    --fields customerName,records[].loanId --out credit.json
```

`_fields` cevabı upstream'den sonra, redaction'dan **önce** kırpar; kazanç `_meta["io.mcpgw/projection"]`'dadır.
`python -m mcpgw.cli` eski adıyla aynı CLI'ı çalıştırır.

## Gözlemlenebilirlik

- **Prometheus** (`GET :8080/metrics`): `mcpgw_tool_calls_total{server,tool,outcome}` (ok, error, denied,
  rate_limited), `mcpgw_tool_call_duration_seconds`, `mcpgw_redactions_total{server,kind}`,
  `mcpgw_auth_failures_total`, `mcpgw_config_version`. MCPFx sunucuları da `/metrics` sunar.
- **OpenTelemetry:** `POST /{server}/mcp` → `mcp.tools/call` → `upstream.<kind>`; W3C `traceparent` Muttley üzerinden
  backend'e taşınır (HTTP header, gRPC metadata, TChannel arg2, MCP header). `OTEL_EXPORTER_OTLP_ENDPOINT` verilirse
  OTLP/HTTP ile gönderilir (compose'da Jaeger). Son span'ler `GET :8080/debug/traces`, son çağrı kayıtları `GET :8080/debug/audit`.
- **Audit:** kontrol düzlemi `GET :8002/v1/audit`; veri düzlemi her çağrı için kimlik, uygulama, karar, sonuç, gecikme, maskeleme.

## Diğer ayrıntılar

- **Keşif:** AutoCrawler 30 sn'de bir (ve "Şimdi tara" sinyaliyle) çalışır. Her çalıştırma `ScanIDLRegistry`,
  `QueryHeartbeatMetrics`, `ListManualRegistrations`, servis başına `FetchIDL`, `UpsertVirtualServer`,
  `EnrichAndUpsertTools`, `RetireRemovedTools` activity'lerinden oluşur. IDL'den kalkan araç kapatılır;
  Tool Builder ile eklenen araçlara dokunulmaz.
- **LLM ile açıklama:** `ANTHROPIC_API_KEY` (ya da `ant auth login` profili) varsa Claude ile, yoksa şablonla.
  Model `CRAWLER_LLM_MODEL` (varsayılan `claude-opus-5-5`). Açıklama yalnızca IDL değişince yeniden üretilir;
  sahibin override'ı ve JSON editöründeki şema/binding override'ları asla ezilmez.
- **gRPC:** kod üretimi yok; descriptor set registry'de. Enum isimleri, `int64` string, `Timestamp` RFC 3339.
- **Thrift/TChannel:** IDL metni registry'de; JSON ⇄ Thrift binary (enum isimleri, `i64` sayı, `binary` base64).
  IDL'deki `throws` exception'ları adıyla `isError` olarak döner. Sadeleştirmeler: fragmentation yok, checksum yok.
- **Policy-as-code:** `policies/<server>.yaml`. deny → allow sırası; `has_app` kuralı yalnızca kayıtlı uygulama
  agent'larını eşler; araç override'ı allow'u değiştirir, deny'lar birikir.
- **DLP:** alan adına göre (`phone`, `email`, `iban`, `national_id`, `card_number` …) ve desene göre (e-posta,
  telefon, TR IBAN, Luhn kontrollü kart, checksum'lı TCKN).
- **3P:** şirket içi token dışarı çıkmaz; RFC 8693 ile `aud=jira` token'ı alınır; agent bir kullanıcı adına
  çalışıyorsa `sub` son kullanıcıdır, aracılar `act` zincirindedir.

## Portlar

| Servis | Port | |
|---|---|---|
| gateway | 8080 | `/{server}/mcp`, `/omni/mcp`, `/metrics`, `/debug/traces`, `/debug/audit` |
| registry | 8002 | `/ui`, `/docs`, `/v1/...` |
| idp | 8001 | `/token`, `/token-exchange`, `/.well-known/jwks.json` |
| muttley | 8300 / 8301 / 8302 | HTTP / gRPC / TChannel, `/debug/routes` |
| customer-http / credit-tchannel / document-native | 8103 / 8104 / 8203 | Akbank mock backend'leri (katalogda) |
| cards-http / fx-native | 8105 / 8204 | Henüz kayıtsız ekip servisleri (demoda portaldan kaydedilir) |
| users-http / trips-grpc / logs-native / issues-3p | 8101 / 50051 / 8201 / 8202 | Uber referans mock'ları |
| jaeger / prometheus (docker) | 16686 / 9090 | |

## Dizinler

```
idl/              servis kataloğu (IDL registry) + .proto ve .thrift dosyaları
policies/         sunucu başına policy-as-code
mcpgw/common      settings, snapshot sözleşmesi, protobuf, thrift + tchannel, MCP istemci, personas
mcpgw/idp         mock IdP (JWT, JWKS, RFC 8693, app claim)
mcpgw/registry    control plane: katalog, authz (maker/checker), releases, access (grant), discovery,
                  console (portal uç noktaları), audit, UI sunumu
mcpgw/crawler     AutoCrawler: Cadence workflow mock'u, proto / thrift / OpenAPI / MCP → araç, LLM
mcpgw/gateway     data plane: auth, policy, access, ratelimit, redact, projection, omni, telemetry, handlers/
mcpgw/muttley     service mesh mock'u (HTTP, gRPC, TChannel)
mcpgw/mcpfx.py    native MCP çerçevesi (heartbeat metriği)
mcpgw/aifx.py     Code Mode CLI
ui/               yönetim portalı (React + Akbank CodeWiki tasarım sistemi)
mocks/            customer_http, credit_tchannel, document_native, cards_http, fx_native, users_http, trips_grpc,
                  logs_native, jira_3p
scripts/          run_all, seed, e2e, get_token
```

## POC sınırları

- Native ve 3P çağrılarında her istekte yeni MCP bağlantısı, TChannel'da her çağrıda yeni TCP bağlantısı açılır.
- Rate limit süreç içindedir; birden fazla gateway replikası için Redis gerekir.
- Cadence kalıcı değildir (worker havuzu, deterministik yeniden oynatma yok); Muttley yalnızca yönlendirir (mTLS yok).
- Registry'nin okuma uç noktaları ve `/v1/access/check` açıktır. IdP bir mock'tur.
- Docker imajı build edilip çalıştırılmadı; yalnızca compose sözdizimi doğrulandı.
