import { useCallback, useEffect, useState } from "react"
import { api, ApiError, getToken, setToken, type Changes, type Me, type Release, type Server } from "@/api"
import { toast } from "@/components/ui/toast"

export type Store = {
  me: Me | null
  servers: Server[]
  changes: Changes | null
  releases: Release[]
  loading: boolean
  offline: boolean
  refresh: () => Promise<void>
  canManage: (ownerTeam: string) => boolean
  canApprove: (r: Release) => boolean
}

export function useStore(): Store {
  const [me, setMe] = useState<Me | null>(null)
  const [servers, setServers] = useState<Server[]>([])
  const [changes, setChanges] = useState<Changes | null>(null)
  const [releases, setReleases] = useState<Release[]>([])
  const [loading, setLoading] = useState(true)
  const [offline, setOffline] = useState(false)

  const refresh = useCallback(async () => {
    try {
      const [s, c, r] = await Promise.all([api.servers(), api.changes(), api.releases()])
      setServers(s)
      setChanges(c)
      setReleases(r)
      setOffline(false)
    } catch {
      setOffline(true) // registry erişilemiyor (ör. yeniden başlıyor); bir sonraki turda tekrar denenir
      setLoading(false)
      return
    }
    if (getToken()) {
      try {
        setMe(await api.me())
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) {
          // süresi dolmuş ya da IdP anahtarı değişmiş token: bir kez sil, sürekli 401 üretmesin
          setToken("")
          setMe(null)
          toast.warning("Oturumun geçersiz oldu", { description: "Hesap sekmesinden yeniden giriş yap." })
        }
      }
    } else {
      setMe(null)
    }
    setLoading(false)
  }, [])

  useEffect(() => {
    refresh()
    const id = setInterval(refresh, 5000) // başka biri onay/öneri yaptıysa görünsün
    return () => clearInterval(id)
  }, [refresh])

  const canManage = useCallback(
    (team: string) => !!me && (me.is_admin || me.groups.includes(team)),
    [me],
  )
  const ownerOf = useCallback((name: string) => servers.find((s) => s.name === name)?.owner_team ?? "", [servers])
  const canApprove = useCallback(
    (r: Release) => r.status === "pending" && !!me && r.author !== me.sub && r.servers.every((s) => canManage(ownerOf(s))),
    [me, canManage, ownerOf],
  )

  return { me, servers, changes, releases, loading, offline, refresh, canManage, canApprove }
}
