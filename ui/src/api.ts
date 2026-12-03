// Registry API istemcisi ve tipleri. Token localStorage'da durur; yazma çağrıları onu gönderir.

export type Rule = {
  actor_types?: string[]
  groups?: string[]
  subjects?: string[]
  has_obo?: boolean
}

export type Policy = {
  allow?: Rule[] | null
  deny?: Rule[]
  tools?: Record<string, unknown>
  rate_limit?: { requests_per_minute: number; burst?: number } | null
  redaction?: { enabled: boolean; exempt_groups: string[] }
}

export type Tool = {
  name: string
  enabled: boolean
  description: string
  description_override: string | null
  effective_description: string
  description_source: string
  input_schema: Record<string, unknown>
}

export type Server = {
  name: string
  kind: "http" | "grpc" | "native" | "thirdparty"
  upstream: string
  description: string
  owner_team: string
  source: "catalog" | "heartbeat" | "manual"
  created_by: string
  enabled: boolean
  policy: Policy
  audience?: string | null
  tools: Tool[]
}

export type DiffEntry = {
  server: string
  tool?: string
  op: string
  field?: string
  before?: unknown
  after?: unknown
}

export type Release = {
  id: number
  status: "pending" | "published" | "rejected" | "superseded"
  kind: "change" | "rollback" | "initial"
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
  groups: string[]
  is_admin: boolean
  can_register: boolean
  teams: string[]
}

export type Changes = { live_release: number; changes: DiffEntry[]; servers: string[] }

const TOKEN_KEY = "mcpgw.token"
export const getToken = () => localStorage.getItem(TOKEN_KEY) ?? ""
export const setToken = (t: string) => localStorage.setItem(TOKEN_KEY, t.trim())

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
    const msg = typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : `HTTP ${r.status}`
    throw new ApiError(r.status, msg)
  }
  return data as T
}

export const api = {
  me: () => request<Me>("GET", "/v1/me"),
  servers: () => request<Server[]>("GET", "/v1/servers"),
  changes: () => request<Changes>("GET", "/v1/changes"),
  releases: () => request<Release[]>("GET", "/v1/releases"),
  release: (id: number) => request<Release>("GET", `/v1/releases/${id}`),
  propose: (message: string) => request<Release>("POST", "/v1/releases", { message }),
  approve: (id: number) => request<Release>("POST", `/v1/releases/${id}/approve`),
  reject: (id: number) => request<Release>("POST", `/v1/releases/${id}/reject`),
  rollback: (id: number) => request<Release>("POST", `/v1/releases/${id}/rollback`, {}),
  setServer: (name: string, on: boolean) => request<Server>("POST", `/v1/servers/${name}/${on ? "enable" : "disable"}`),
  setTool: (srv: string, tool: string, on: boolean) =>
    request<Tool>("POST", `/v1/servers/${srv}/tools/${tool}/${on ? "enable" : "disable"}`),
  override: (srv: string, tool: string, description: string | null) =>
    request<Tool>("PUT", `/v1/servers/${srv}/tools/${tool}/override`, { description }),
  policy: (srv: string, policy: Policy) => request<Server>("PUT", `/v1/servers/${srv}/policy`, policy),
  register: (body: {
    name: string
    kind: "native" | "thirdparty"
    upstream: string
    owner_team: string
    description: string
    audience?: string
    allowed_groups?: string[]
  }) => request<Server>("POST", "/v1/servers", body),
}

export function claimsOf(token: string): { sub?: string; groups?: string[]; exp?: number } | null {
  try {
    return JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")))
  } catch {
    return null
  }
}
