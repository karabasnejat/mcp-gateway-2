import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react"
import {
  api, ApiError, getPersonaKey, getToken, setPersonaKey, setToken,
  type AccessRequest, type Application, type CatalogTool, type Team, type Changes, type Health, type Me, type Persona, type Release, type Server,
} from "@/api"

type ToastMsg = { id: number; text: string; kind: "info" | "error" }

export type Store = {
  me: Me | null
  persona: Persona | null
  personas: Persona[]
  servers: Server[]
  tools: CatalogTool[]
  changes: Changes | null
  releases: Release[]
  apps: Application[]
  health: Health | null
  teams: Team[]
  accessRequests: AccessRequest[]
  loading: boolean
  offline: boolean
  toastMsg: ToastMsg | null
  refresh: () => Promise<void>
  switchPersona: (key: string) => Promise<void>
  signOut: () => void
  notify: (text: string, kind?: "info" | "error") => void
  dismissToast: () => void
  canManage: (team: string) => boolean
  canDecide: (team: string) => boolean
  ownerOf: (server: string) => string
  canApprove: (r: Release) => boolean
  personaOpen: boolean
  setPersonaOpen: (v: boolean) => void
  run: <T>(fn: () => Promise<T>, ok?: string) => Promise<T | undefined>
}

const Ctx = createContext<Store | null>(null)

export function useStore(): Store {
  const s = useContext(Ctx)
  if (!s) throw new Error("StoreProvider missing")
  return s
}

export function StoreProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [personas, setPersonas] = useState<Persona[]>([])
  const [personaKey, setPKey] = useState(getPersonaKey())
  const [servers, setServers] = useState<Server[]>([])
  const [tools, setTools] = useState<CatalogTool[]>([])
  const [changes, setChanges] = useState<Changes | null>(null)
  const [releases, setReleases] = useState<Release[]>([])
  const [apps, setApps] = useState<Application[]>([])
  const [health, setHealth] = useState<Health | null>(null)
  const [teams, setTeams] = useState<Team[]>([])
  const [accessRequests, setAccessRequests] = useState<AccessRequest[]>([])
  const [loading, setLoading] = useState(true)
  const [offline, setOffline] = useState(false)
  const [toastMsg, setToast] = useState<ToastMsg | null>(null)
  const [personaOpen, setPersonaOpen] = useState(false)

  const notify = useCallback((text: string, kind: "info" | "error" = "info") => {
    const id = Date.now()
    setToast({ id, text, kind })
    setTimeout(() => setToast((t) => (t?.id === id ? null : t)), kind === "error" ? 7000 : 3500)
  }, [])

  const refresh = useCallback(async () => {
    try {
      const [s, t, c, r, a, h, tm, ar] = await Promise.all([
        api.servers(), api.tools(), api.changes(), api.releases(), api.applications(), api.health().catch(() => null),
        api.teams(), api.accessRequests(),
      ])
      setServers(s); setTools(t); setChanges(c); setReleases(r); setApps(a); setHealth(h); setTeams(tm); setAccessRequests(ar)
      setOffline(false)
    } catch {
      setOffline(true) // registry yeniden başlıyor olabilir; bir sonraki turda tekrar denenir
      setLoading(false)
      return
    }
    if (getToken()) {
      try {
        setMe(await api.me())
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          // IdP yeniden başladıysa token geçersizdir: seçili kimlikle sessizce yenile
          const key = getPersonaKey()
          if (key) {
            try {
              setToken((await api.devToken(key)).access_token)
              setMe(await api.me())
            } catch {
              setToken(""); setMe(null)
            }
          } else {
            setToken(""); setMe(null)
          }
        }
      }
    } else {
      setMe(null)
    }
    setLoading(false)
  }, [])

  useEffect(() => {
    api.personas().then(setPersonas).catch(() => {})
    refresh()
    const id = setInterval(refresh, 4000) // başka biri onay/öneri yaptıysa görünsün
    return () => clearInterval(id)
  }, [refresh])

  const switchPersona = useCallback(async (key: string) => {
    const { access_token } = await api.devToken(key)
    setToken(access_token)
    setPersonaKey(key)
    setPKey(key)
    setMe(await api.me())
    notify("Giriş yapıldı")
  }, [notify])

  const signOut = useCallback(() => {
    setToken(""); setPersonaKey(""); setPKey(""); setMe(null)
  }, [])

  const canManage = useCallback((team: string) => !!me && (me.is_admin || me.groups.includes(team)), [me])
  const canDecide = useCallback((team: string) => !!me && me.groups.includes("mcp-owner") && me.groups.includes(team), [me])
  const ownerOf = useCallback((name: string) => servers.find((s) => s.name === name)?.owner_team ?? "", [servers])
  const canApprove = useCallback(
    (r: Release) => r.status === "pending" && !!me && r.author !== me.sub && r.servers.every((s) => canDecide(ownerOf(s))),
    [me, canDecide, ownerOf],
  )

  const run = useCallback(async <T,>(fn: () => Promise<T>, ok?: string) => {
    try {
      const out = await fn()
      if (ok) notify(ok)
      await refresh()
      return out
    } catch (e) {
      notify(e instanceof Error ? e.message : String(e), "error")
      return undefined
    }
  }, [notify, refresh])

  const persona = personas.find((p) => p.key === personaKey) ?? null

  const value = useMemo<Store>(() => ({
    me, persona, personas, servers, tools, changes, releases, apps, health, teams, accessRequests, loading, offline, toastMsg,
    refresh, switchPersona, signOut, notify, dismissToast: () => setToast(null),
    canManage, canDecide, ownerOf, canApprove, personaOpen, setPersonaOpen, run,
  }), [me, persona, personas, servers, tools, changes, releases, apps, health, teams, accessRequests, loading, offline, toastMsg,
    refresh, switchPersona, signOut, notify, canManage, canDecide, ownerOf, canApprove, personaOpen, run])

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}
