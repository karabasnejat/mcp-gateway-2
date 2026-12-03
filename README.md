# MCP Gateway POC

Uber'in [MCP Gateway](https://www.uber.com/au/en/blog/designing-mcp-gateway/) mimarisinden esinlenen,
uçtan uca çalışan bir POC. REST, gRPC, ekiplerin kendi MCP sunucularını ve 3. parti MCP sunucularını
**hiç değiştirmeden**, tek bir güvenlik ve yönetişim katmanının arkasında MCP aracı olarak sunar.

```
                     ┌── CONTROL PLANE ───────────────────────────────────────────────┐
 idl/catalog.yaml ─► │ Crawler: proto derle / OpenAPI çek / heartbeat & elle kayıt →    │
 heartbeat ────────► │          listTools → (LLM ile açıklama) → registry'ye KAPALI yaz │
 UI / API kaydı ───► │ Registry: draft ─► release önerisi ─► 4 göz onayı ─► yayın        │
   (mcp-registrar)   │           roller + sahip ekip · diff · ret · rollback · /ui       │
                     └────┬──────────────────────────────────────────────────────────┘
                          │ GET /v1/snapshot (yalnızca onaylı release, ETag, 2 sn)
 MCP client ─► Gateway   POST /{server}/mcp   ·   POST /omni/mcp   ·   gw CLI
 (Claude Code, │ AuthN (JWT) → ABAC (varsayılan: yalnızca sahip ekip) → rate limit
  agent)       │ → upstream → projection (_fields) → PII redaction → metrik/trace/audit
               ├─ http        args → path/query/body ──────────────► users-http (REST)
               ├─ grpc        JSON ⇄ protobuf (kod üretmeden) ─────► trips-grpc
               ├─ native      MCP proxy ───────────────────────────► logs-native
               └─ thirdparty  RFC 8693 token exchange + proxy ─────► issues-3p (aud=jira)
                  traceparent + kimlik header'ları upstream'e taşınır
```

## Durum

| Faz | İçerik | |
|---|---|---|
| 0–1 | Mock IdP, registry + snapshot, gateway, HTTP handler | ✅ |
| 2 | Crawler (proto / OpenAPI), dinamik gRPC, LLM ile açıklama, owner override | ✅ |
| 3 | ABAC policy, PII redaction, token bucket rate limit | ✅ |
| 4 | Native MCP proxy (heartbeat), 3P + RFC 8693 token exchange | ✅ |
| 5 | Draft → release, diff, dört göz onayı, ret, rollback | ✅ |
| + | **Erişim modeli:** kayıt rolü, sahip ekip, varsayılan-kapalı erişim; **Rare UI** ile yeni yönetim arayüzü | ✅ |
| + | **Mimari sekmesi:** bileşen haritası, istek akışı, Uber eşlemesi, ASD-STE100 kullanım kılavuzu | ✅ |
| 6 | Omni MCP (artımlı keşif), response projection, `gw` CLI (Code Mode) | ✅ |
| 7 | Prometheus metrikleri, OpenTelemetry trace'leri (W3C traceparent) | ✅ |

`scripts/e2e.py` **126 kontrol** çalıştırır, tekrar tekrar çalıştırılabilir.

## Çalıştırma

### Lokal (Windows, PowerShell)

> Proje yolu çok uzunsa Windows pip kurulumunu reddeder (WinError 206). Venv'i kısa bir yola koyun.

```powershell
python -m venv C:\Users\$env:USERNAME\.venvs\mcpgw-poc
$py = "C:\Users\$env:USERNAME\.venvs\mcpgw-poc\Scripts\python.exe"
& $py -m pip install -r requirements.txt
cd ui; npm install; npm run build; cd ..           # yönetim arayüzü (Node 20+)
$env:PYTHONPATH = (Get-Location).Path
& $py scripts\run_all.py --fresh --seed             # 7 servis + crawler + ilk onaylı release
```

Başka bir terminalde:

```powershell
& $py scripts\e2e.py
```

Arayüz: **http://127.0.0.1:8002/ui** · UI geliştirme: `cd ui; npm run dev` (API'yi registry'ye proxy'ler).

### Docker

```powershell
docker compose up --build      # + Jaeger (http://localhost:16686) ve Prometheus (http://localhost:9090)
```

## Erişim modeli: kim kaydeder, kim yönetir, kim kullanır

Kimlik IdP JWT'sinden gelir; roller ve ekipler token'daki `groups` alanındadır.

| Kim | Ne yapabilir |
|---|---|
| `mcp-registrar` rolü | Yeni MCP sunucusu kaydeder (UI'da "Kayıt" veya `POST /v1/servers`). Yalnızca **üyesi olduğu ekip adına**. |
| Sahip ekip (`owner_team`) | Kendi sunucularını yönetir: araç aç/kapat, açıklama, erişim politikası, release öner/onayla. |
| `mcp-crawler` (servis) | Keşfedilen sunucu/araçları günceller, IDL'den kalkan aracı kapatır. Açamaz, policy'ye dokunamaz. |
| `platform-admins` | Her şey. |
| Herkes (token'sız) | Katalog ve release geçmişini okuyabilir; hiçbir şeye yazamaz. |

- **Varsayılan kapalı:** Elle kaydedilen sunucunun politikası `yalnızca sahip ekip` olarak başlar. Politika tamamen
  silinse bile gateway, allow listesi olmayan bir sunucuyu yalnızca `owner_team` üyelerine açar.
  Başka ekipler sunucuyu ne `tools/list`'te ne de Omni keşfinde görür; çağırırlarsa reddedilir.
- **Ele geçirme koruması:**
  - Heartbeat de bir kayıttır: `mcp-registrar` rolü ve sahip ekip üyeliği ister.
  - Başka bir ekibin sunucu adıyla heartbeat göndermek 403 döner.
  - Sahipliği yalnızca admin değiştirebilir.
- **Yayın:** Kayıt ve düzenlemeler draft'tır. Canlıya çıkmaları için aynı ekipten ikinci bir kişinin onayı gerekir.

## Yönetim arayüzü

`ui/` altında React + Vite + Tailwind. Görsel dil ve animasyonlu bileşenler
[Rare UI](https://www.rareui.com)'dan (shadcn CLI ile eklendi, MIT + Commons Clause, atıf gerekir):
toast, animated counter, gooey nav, notification bell, delete button, theme selector, code block.

- **Genel bakış:**
  - Canlı release, açık sunucu ve araç sayısı, onay bekleyen release'ler
  - Bekleyen diff ve "Release öner"
- **Katalog:**
  - Sunucu kartları; kayıt kaynağı ve kaydeden kişi
  - "Kimler kullanabilir" editörü
  - Araç aç/kapat, açıklama düzenleme, "Bağlan" (Claude Code komutu)
  - Yönetemediğin sunucular salt okunur
- **Release'ler:**
  - Onay bekleyenler ve geçmiş
  - Onayla, reddet, "buna dön"
  - Diff görünümü
- **Kayıt:** native ya da 3P MCP sunucusu kaydı (yalnızca `mcp-registrar`).
- **Hesap:**
  - Demo kişileri arasında geçiş: maya, omer, deniz, ece, alice, root
  - Token yapıştırma, açık/koyu tema
- **Zil:** senin onayını bekleyen release sayısı.
- **Mimari:**
  - Tıklanabilir bileşen haritası. Her bileşen için ne yaptığı, Uber'deki karşılığı, kod dosyaları ve bir örnek gösterilir.
  - Bir `tools/call`'un 7 katmanlık yolculuğu (animasyonlu).
  - Yönetişim yaşam döngüsü ve Uber ↔ POC eşleme tablosu.
  - **ASD-STE100** formatında kullanım kılavuzu: 9 prosedür, CAUTION/NOTE uyarıları ve örnek komutlar.
    STE yalnızca İngilizce için tanımlı olduğundan prosedürler İngilizcedir.

> `POST /v1/dev/token` yalnızca geliştirme içindir (UI'dan kişi değiştirmek için mock IdP'ye proxy).
> `REGISTRY_DEV_LOGIN=false` ile kapatılır; gerçek kurulumda SSO kullanılır.

## Omni MCP, projection ve CLI

**Omni MCP**

`POST /omni/mcp` tüm sunucular için tek bir endpoint'tir. Yalnızca dört araç sunduğu için bağlam küçük kalır:

```
discover_servers(query?) → discover_tools(server, query?) → get_tool_schema(server, tool) → invoke_tool(server, tool, arguments)
```

Keşif, çağıranın erişebildikleriyle sınırlıdır. Çağrılar policy, rate limit, projection, redaction ve audit
zincirinden aynen geçer.

```powershell
claude mcp add --transport http mcp-omni http://127.0.0.1:8080/omni/mcp --header "Authorization: Bearer $tok"
```

**Response projection**

Gateway her aracın şemasına opsiyonel bir `_fields` parametresi ekler. Örnek:
`["status", "driver.name", "items[].id"]`.

- Cevap upstream'den sonra, redaction'dan **önce** kırpılır.
- Kırpılan veriler maskelenmek için taranmaz bile.
- Kazanç `_meta["io.mcpgw/projection"]`'da raporlanır.
- `GW_PROJECTION=false` ile kapatılır.

**`gw` CLI (Code Mode)**

Kodlama ajanları MCP kurmadan kabuktan kullanır. Çıktı dosyaya yazılıp grep'lenebilir.

```powershell
& $py -m mcpgw.cli login alice --groups support
& $py -m mcpgw.cli mcp list
& $py -m mcpgw.cli mcp search "cancel ride"
& $py -m mcpgw.cli mcp schema trips.get_trip
& $py -m mcpgw.cli mcp call trips.get_trip --args '{"trip_id":"t-42"}' --fields status,driver.name --out trip.json
```

## Gözlemlenebilirlik

- **Prometheus** (`GET :8080/metrics`):
  - `mcpgw_tool_calls_total{server,tool,outcome}`
    - outcome değerleri: `ok`, `error`, `denied`, `rate_limited`
  - `mcpgw_tool_call_duration_seconds`
  - `mcpgw_redactions_total{server,kind}`
  - `mcpgw_auth_failures_total`
  - `mcpgw_config_version`
- **OpenTelemetry:**
  - Span zinciri: `POST /{server}/mcp` → `mcp.tools/call` → `upstream.<kind>`.
  - W3C `traceparent` upstream'e iletilir (HTTP header, gRPC metadata, MCP header); backend aynı trace'te görünür.
  - Her cevapta `_meta["io.mcpgw/trace_id"]` alanı bulunur. Audit log satırları da `trace_id` taşır.
  - `OTEL_EXPORTER_OTLP_ENDPOINT` verilirse span'ler OTLP/HTTP ile gönderilir (compose'da Jaeger).
  - Son span'ler `GET :8080/debug/traces?trace_id=...` adresinde tutulur.

## Diğer özellikler (önceki fazlar)

- **Keşif:** `idl/catalog.yaml` (gRPC proto ve OpenAPI), native sunucuların heartbeat'i ve elle kayıt.
  - Crawler 30 sn'de bir tarar.
  - Yeni araçlar **kapalı** başlar.
  - IDL'den kalkan araç kapatılır.
- **LLM ile açıklama:** `ANTHROPIC_API_KEY` (ya da `ant auth login` profili) varsa Claude ile, yoksa şablonla.
  - Model `CRAWLER_LLM_MODEL` ile seçilir; varsayılan `claude-opus-5-5`.
  - Açıklama yalnızca IDL değişince yeniden üretilir.
  - Sahibin override'ı asla ezilmez.
- **gRPC:**
  - Kod üretimi yok; descriptor set registry'de tutulur.
  - Protobuf JSON eşlemesi: enum isimleri, `int64` string olarak, `Timestamp` RFC 3339 olarak.
- **Policy-as-code:** `policies/<server>.yaml`.
  - deny → allow sırası; araç override'ı sunucunun allow'unu değiştirir, deny'lar birikir.
  - Redaction'dan muaf gruplar tanımlanabilir.
  - Araç bazında rate limit verilebilir.
- **PII redaction:** alan adına göre (`phone`, `email`, …) ve desene göre (e-posta, telefon, TR IBAN, Luhn kontrollü kart, TCKN).
- **3P:**
  - Şirket içi token dışarı çıkmaz; RFC 8693 ile `aud=jira` token'ı alınır.
  - Agent bir kullanıcı adına çalışıyorsa `sub` son kullanıcıdır; aracılar `act` zincirinde durur.

## Portlar

| Servis | Port | |
|---|---|---|
| gateway | 8080 | `/{server}/mcp`, `/omni/mcp`, `/metrics`, `/debug/traces`, `/debug/servers` |
| registry | 8002 | `/ui`, `/docs`, `/v1/...` |
| idp | 8001 | `/token`, `/token-exchange`, `/.well-known/jwks.json` |
| users-http / trips-grpc / logs-native / issues-3p | 8101 / 50051 / 8201 / 8202 | mock upstream'ler |
| jaeger / prometheus (docker) | 16686 / 9090 | |

## Dizinler

```
idl/              servis kataloğu + .proto dosyaları
policies/         sunucu başına policy-as-code
mcpgw/common      settings, snapshot sözleşmesi, protobuf, MCP istemci, token exchange, servis token'ları
mcpgw/idp         mock IdP (JWT, JWKS, RFC 8693)
mcpgw/registry    control plane: katalog, authz, heartbeat, releases, diff, UI sunumu
mcpgw/crawler     proto / OpenAPI / MCP → araç, LLM zenginleştirme, tarama döngüsü
mcpgw/gateway     data plane: auth, policy, ratelimit, redact, projection, omni, telemetry, handlers/
mcpgw/cli.py      gw CLI
ui/               yönetim arayüzü (React + Rare UI)
mocks/            users_http, trips_grpc, logs_native, jira_3p
observability/    prometheus.yml
scripts/          run_all, seed, e2e, get_token
```

## POC sınırları

- Native ve 3P çağrılarında her istekte yeni MCP bağlantısı açılır; üretimde bağlantı havuzu gerekir.
- Rate limit süreç içindedir; birden fazla gateway replikası için Redis gerekir.
- Registry'nin okuma endpoint'leri açıktır. IdP bir mock'tur.
- Docker imajı build edilip çalıştırılmadı; yalnızca compose sözdizimi doğrulandı.
