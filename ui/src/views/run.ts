import { toast } from "@/components/ui/toast"
import type { Store } from "@/store"

/** Bir API çağrısını Rare UI toast'ıyla (yükleniyor -> başarılı/hata) çalıştırır ve veriyi tazeler. */
export async function run<T>(
  task: Promise<T>,
  store: Pick<Store, "refresh">,
  messages: { loading: string; success: string | ((v: T) => string) },
): Promise<T | undefined> {
  try {
    const v = await toast.promise(task, {
      loading: messages.loading,
      success: messages.success,
      error: (e: unknown) => (e instanceof Error ? e.message : String(e)),
    })
    await store.refresh()
    return v
  } catch {
    await store.refresh()
    return undefined
  }
}
