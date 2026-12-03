import { useState } from "react"
import { GooeyNav } from "@/components/ui/gooey-nav"
import { NotificationBell } from "@/components/ui/notification-bell"
import { Toaster } from "@/components/ui/toast"
import { useStore } from "@/store"
import { Account } from "@/views/account"
import { Architecture } from "@/views/architecture"
import { Catalog } from "@/views/catalog"
import { Overview } from "@/views/overview"
import { Register } from "@/views/register"
import { Releases } from "@/views/releases"

const TABS = [
  { label: "Genel bakış", title: "Genel bakış", sub: "Canlı config ve henüz yayınlanmamış değişiklikler." },
  { label: "Katalog", title: "Katalog", sub: "Sunucular, araçlar ve kimlerin kullanabileceği." },
  { label: "Release'ler", title: "Release'ler", sub: "Her değişiklik dört göz onayıyla canlıya çıkar ve geri alınabilir." },
  { label: "Kayıt", title: "MCP sunucusu kaydet", sub: "Yalnızca mcp-registrar rolü, yalnızca kendi ekibin adına." },
  { label: "Hesap", title: "Hesap", sub: "Kim olduğun, ne yapabileceğini belirler." },
  { label: "Mimari", title: "Mimari", sub: "Uber MCP Gateway'den esinlenen yapının tamamı, istek akışı ve kullanım kılavuzu." },
]

function Mark() {
  return (
    <svg viewBox="0 0 24 24" className="size-[18px]" aria-hidden>
      <path d="M12 2.5 20.5 7v10L12 21.5 3.5 17V7z" fill="#FF5B24" />
      <path d="M8 9.5h8M8 12h8M8 14.5h5" stroke="#fff" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  )
}

export default function App() {
  const store = useStore()
  const [tab, setTab] = useState(0)
  const approvable = store.releases.filter(store.canApprove).length
  const t = TABS[tab]

  return (
    <div className="min-h-screen">
      <div className="pointer-events-none fixed inset-x-0 top-0 h-[420px] bg-[radial-gradient(60%_60%_at_50%_0%,rgba(255,91,36,0.10),transparent_70%)]" />
      <header className="sticky top-0 z-20 border-b border-border/60 bg-background/80 backdrop-blur-xl">
        <div className="mx-auto flex max-w-[1180px] items-center gap-3 px-5 py-3">
          <div className="flex h-10 items-center gap-2 rounded-full border border-border bg-card px-3.5 text-[14px] font-semibold tracking-tight">
            <Mark /> MCP Gateway
          </div>
          <div className="hidden flex-1 justify-center md:flex">
            <GooeyNav items={TABS.map((x) => x.label)} value={tab} onChange={setTab} size="sm" />
          </div>
          <div className="ml-auto flex items-center gap-2 md:ml-0">
            <NotificationBell
              count={approvable}
              size={40}
              color="orange"
              aria-label={`${approvable} release onayını bekliyor`}
              title={`${approvable} release senin onayını bekliyor`}
              onClick={() => setTab(2)}
              className="rounded-full border border-border bg-card"
            />
            <button
              onClick={() => setTab(4)}
              className="flex h-10 items-center gap-2 rounded-full border border-border bg-card pl-1.5 pr-3.5 text-[13px] hover:bg-accent"
            >
              <span className="grid size-7 place-items-center rounded-full bg-primary text-[12px] font-semibold uppercase text-primary-foreground">
                {store.me?.sub[0] ?? "?"}
              </span>
              <span className="font-medium">{store.me?.sub ?? "Giriş yap"}</span>
            </button>
          </div>
        </div>
        <div className="flex justify-center pb-3 md:hidden">
          <GooeyNav items={TABS.map((x) => x.label)} value={tab} onChange={setTab} size="xs" />
        </div>
      </header>

      <main className="relative mx-auto grid max-w-[1180px] gap-7 px-5 pb-20 pt-10">
        {store.offline && (
          <div className="rounded-2xl border border-warning/40 bg-warning/[0.08] px-4 py-3 text-[13px]">
            Registry'ye ulaşılamıyor; birkaç saniye içinde yeniden denenecek.
          </div>
        )}
        <div className="grid gap-2">
          <h1 className="text-[40px] font-semibold leading-[1.05] tracking-[-0.03em] md:text-[48px]">{t.title}</h1>
          <p className="text-[15px] text-muted-foreground">{t.sub}</p>
        </div>
        {store.loading ? (
          <div className="h-40 animate-pulse rounded-[22px] border border-border bg-card" />
        ) : tab === 0 ? (
          <Overview store={store} />
        ) : tab === 1 ? (
          <Catalog store={store} />
        ) : tab === 2 ? (
          <Releases store={store} />
        ) : tab === 3 ? (
          <Register store={store} onDone={() => setTab(1)} />
        ) : tab === 4 ? (
          <Account store={store} />
        ) : (
          <Architecture />
        )}
      </main>

      <footer className="mx-auto max-w-[1180px] px-5 pb-10 text-[12px] text-muted-foreground">
        Arayüz bileşenleri:{" "}
        <a className="underline decoration-border underline-offset-4 hover:text-foreground" href="https://www.rareui.com" target="_blank" rel="noreferrer">
          Rare UI
        </a>{" "}
        (toast, animated counter, gooey nav, notification bell, delete button, theme selector, code block).
      </footer>
      <Toaster position="bottom-right" />
    </div>
  )
}
