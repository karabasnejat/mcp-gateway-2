// Registry API istemcisi ve tipleri. Token localStorage'da durur; yazma çağrıları onu gönderir.

export type Kind = "http" | "grpc" | "tchannel" | "native" | "thirdparty"

export type Rule = { actor_types?: string[]; groups?: string[]; subjects?: string[]; has_obo?: boolean; has_app?: boolean }
export type Policy = {
  allow?: Rule[] | null
  deny?: Rule[]
  tools?: Record<string, unknown>
  rate_limit?: { requests_per_minute: number; burst?: number } | null
  redaction?: { enabled: boolean; exempt_groups: string[] }
}

export type ServerTool = {
  name: string
  enabled: boolean
  description: string
  description_override: string | null
  effective_description: string
  effective_input_schema: Record<string, unknown>
  effective_binding: Record<string, unknown>
  description_source: string
  origin: "crawler" | "builder"
  overrides: Record<string, unknown>
  input_schema: Record<string, unknown>
  binding: Record<string, unknown>
}

export type Server = {
  name: string
  kind: Kind
  upstream: string
  description: string
  owner_team: string
  tier: number
  source: "catalog" | "heartbeat" | "manual"
  created_by: string
  enabled: boolean
  live: boolean
  agents: string[]
  policy: Policy
  audience?: string | null
  idl_hash?: string | null
  config_keys: string[]
  tools: ServerTool[]
}

export type ToolStatus = "published" | "draft" | "pending" | "disabled"
export type CatalogTool = {
  server: string
  server_kind: Kind
  owner_team: string
  tier: number
  name: string
  status: ToolStatus
  enabled: boolean
  live: boolean
  pending_release: number | null
  origin: "crawler" | "builder"
  apps: string[]
  description_source: string
  description: string
  input_schema: Record<string, unknown>
  binding: Record<string, unknown>
  has_overrides: boolean
}

export type DiffEntry = { server: string; tool?: string; op: string; field?: string; before?: unknown; after?: unknown }

export type Release = {
  id: number
  status: "pending" | "published" | "rejected" | "superseded"
  kind: "change" | "rollback" | "initial" | "emergency"
  message: string
  author: string
  approver: string | null
  base_release_id: number | null
  rollback_of: number | null
  created_at: string
  decided_at: string | null
  servers: string[]
  changes: number
  diff?: DiffEntry[]
}

export type Me = {
  sub: string
  actor_type?: string
  app?: string | null
  groups: string[]
  is_admin: boolean
  is_owner: boolean
  can_register: boolean
  teams: string[]
  role: "admin" | "owner" | "developer" | "agent" | "viewer" | "app_owner"
  name: string
  title: string
  apps_owned: string[]
  team_names: Record<string, string>
}

export type Persona = {
  key: string
  name: string
  title: string
  label: string
  team: string
  role: string
  sub: string
  actor_type: "human" | "agent" | "service"
  app?: string
  groups: string[]
  note: string
}

export type Application = {
  name: string
  display_name: string
  owner_team: string
  description: string
  created_by: string
  grants: Record<string, string[]>
}

export type Team = {
  key: string
  name: string
  kind: "platform" | "service" | "consumer"
  about: string
  servers: string[]
  tools: number
  tools_enabled: number
  members: { key: string; name: string; title: string; role: string }[]
}
export type AccessRequest = {
  id: number
  app: string
  server: string
  tool: string
  reason: string
  requested_by: string
  status: "pending" | "approved" | "rejected"
  decided_by: string | null
  decision_note: string
  created_at: string
  decided_at: string | null
}

export type Changes = { live_release: number; changes: DiffEntry[]; servers: string[] }

export type WorkflowEvent = { id: number; ts: string; type: string; activity?: string; [k: string]: unknown }
export type DiscoveryRun = {
  id: number
  workflow_id: string
  run_id: string
  trigger: string
  status: string
  started_at: string
  finished_at: string | null
  history: WorkflowEvent[]
  results: Record<string, Record<string, number | string>>
}
export type Heartbeat = { name: string; url: string; owner_team: string; description: string; tier: number; framework: string; age_seconds: number }

export type CallRecord = {
  ts: number
  request_id: string
  trace_id: string | null
  caller: string
  actor_type: string
  app: string | null
  obo: string | null
  server: string
  kind: Kind
  tool: string
  decision: string
  outcome: "ok" | "error" | "denied" | "rate_limited"
  redactions: Record<string, number>
  is_error: boolean
  latency_ms: number
}
export type Span = { name: string; trace_id: string; span_id: string; parent_id: string | null; duration_ms: number; status: string; attributes: Record<string, unknown> }
export type Mesh = {
  listeners: Record<string, number>
  routes: { service: string; protocol: string; upstream: string }[]
  requests: { service: string; protocol: string; count: number }[]
  errors: { service: string; protocol: string; count: number }[]
}
export type Health = {
  live_release: number
  grants_version: number
  components: { name: string; key: string; ok: boolean; detail?: string }[]
  gateways: { name: string; config_version: number | null; access_version: number | null; in_sync: boolean; reachable: boolean }[]
}
export type AuditEvent = { id: number; ts: string; actor: string; action: string; target: string; detail: Record<string, unknown> }
export type RpcResult = {
  http_status: number
  latency_ms: number
  response: Record<string, any>
  trace_id: string | null
  spans: Span[]
  audit: CallRecord | null
}
export type Candidate = { name: string; method: string; path: string; description: string; input_schema: Record<string, unknown>; binding: Record<string, any>; mutating: boolean }

const TOKEN_KEY = "akbank-mcpgw.token"
const PERSONA_KEY = "akbank-mcpgw.persona"
export const getToken = () => localStorage.getItem(TOKEN_KEY) ?? ""
export const setToken = (t: string) => localStorage.setItem(TOKEN_KEY, t.trim())
export const getPersonaKey = () => localStorage.getItem(PERSONA_KEY) ?? ""
export const setPersonaKey = (k: string) => localStorage.setItem(PERSONA_KEY, k)

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "content-type": "application/json" }
  const token = getToken()
  if (token) headers.authorization = `Bearer ${token}`
  const r = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  const data = r.status === 204 ? null : await r.json().catch(() => null)
  if (!r.ok) {
    const detail = data?.detail
    const msg = typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d: any) => d.msg).join("; ") : `HTTP ${r.status}`
    throw new ApiError(r.status, msg)
  }
  return data as T
}

const enc = encodeURIComponent

export const api = {
  me: () => request<Me>("GET", "/v1/me"),
  personas: () => request<Persona[]>("GET", "/v1/personas"),
  devToken: (persona: string) => request<{ access_token: string }>("POST", "/v1/dev/token", { persona }),
  servers: () => request<Server[]>("GET", "/v1/servers"),
  tools: () => request<CatalogTool[]>("GET", "/v1/tools"),
  changes: () => request<Changes>("GET", "/v1/changes"),
  releases: () => request<Release[]>("GET", "/v1/releases"),
  release: (id: number) => request<Release>("GET", `/v1/releases/${id}`),
  propose: (message: string) => request<Release>("POST", "/v1/releases", { message }),
  approve: (id: number) => request<Release>("POST", `/v1/releases/${id}/approve`),
  reject: (id: number, reason: string) => request<Release>("POST", `/v1/releases/${id}/reject`, { reason }),
  rollback: (id: number, message: string) => request<Release>("POST", `/v1/releases/${id}/rollback`, { message }),
  emergencyDisable: (name: string, reason: string) =>
    request<Release>("POST", `/v1/servers/${enc(name)}/emergency-disable`, { reason }),
  setServer: (name: string, on: boolean) => request<Server>("POST", `/v1/servers/${enc(name)}/${on ? "enable" : "disable"}`),
  setTool: (srv: string, tool: string, on: boolean) =>
    request<ServerTool>("POST", `/v1/servers/${enc(srv)}/tools/${enc(tool)}/${on ? "enable" : "disable"}`),
  toolConfig: (srv: string, tool: string, body: { description: string | null; input_schema: unknown; binding: unknown }) =>
    request<ServerTool>("PUT", `/v1/servers/${enc(srv)}/tools/${enc(tool)}/config`, body),
  buildTool: (srv: string, body: Record<string, unknown>) => request<ServerTool>("POST", `/v1/servers/${enc(srv)}/tools`, body),
  policy: (srv: string, policy: Policy) => request<Server>("PUT", `/v1/servers/${enc(srv)}/policy`, policy),
  register: (body: Record<string, unknown>) => request<Server>("POST", "/v1/servers", body),
  teams: () => request<Team[]>("GET", "/v1/teams"),
  accessRequests: () => request<AccessRequest[]>("GET", "/v1/access/requests"),
  requestAccess: (body: { app: string; server: string; tool: string; reason: string }) =>
    request<AccessRequest>("POST", "/v1/access/requests", body),
  decideAccess: (id: number, approve: boolean, note = "") =>
    request<AccessRequest>("POST", `/v1/access/requests/${id}/${approve ? "approve" : "reject"}`, { note }),
  deregister: (name: string) => request<null>("DELETE", `/v1/servers/${enc(name)}`),
  applications: () => request<Application[]>("GET", "/v1/applications"),
  createApp: (body: Record<string, unknown>) => request<Application>("POST", "/v1/applications", body),
  setGrant: (app: string, server: string, tool: string, allowed: boolean) =>
    request<unknown>("PUT", `/v1/applications/${enc(app)}/grants`, { server, tool, allowed }),
  runs: () => request<{ scan_requested: boolean; runs: DiscoveryRun[] }>("GET", "/v1/discovery/runs?limit=15"),
  scan: () => request<unknown>("POST", "/v1/discovery/scan"),
  openapiPreview: (spec: unknown) => request<{ candidates: Candidate[] }>("POST", "/v1/discovery/openapi/preview", { spec }),
  heartbeats: () => request<Heartbeat[]>("GET", "/v1/heartbeats"),
  rpc: (persona: string, server: string, message: unknown) =>
    request<RpcResult>("POST", "/v1/playground/rpc", { persona, server, message }),
  observability: () => request<{ calls: CallRecord[]; muttley: Mesh | null }>("GET", "/v1/observability?limit=500"),
  health: () => request<Health>("GET", "/v1/platform/health"),
  audit: () => request<AuditEvent[]>("GET", "/v1/audit?limit=300"),
}

let rpcId = 1
export const rpcMsg = (method: string, params?: unknown) => ({ jsonrpc: "2.0", id: rpcId++, method, ...(params ? { params } : {}) })
