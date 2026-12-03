// Rare UI'ın görsel diline uyan küçük yapı taşları: çift katmanlı kart, hap butonlar, rozetler, anahtar.
import type { ComponentProps, ReactNode } from "react"
import { cn } from "@/lib/utils"

export function Card({ className, children, ...props }: ComponentProps<"section">) {
  return (
    <section
      className={cn("rounded-[22px] border border-border bg-card p-1.5 shadow-[0_1px_0_rgba(255,255,255,0.03)_inset]", className)}
      {...props}
    >
      {children}
    </section>
  )
}

export function Panel({ className, children, ...props }: ComponentProps<"div">) {
  return (
    <div className={cn("rounded-[17px] border border-border/70 bg-surface p-5", className)} {...props}>
      {children}
    </div>
  )
}

export function CardHeader({ title, hint, right }: { title: ReactNode; hint?: ReactNode; right?: ReactNode }) {
  return (
    <div className="flex items-center gap-3 px-3.5 pb-2.5 pt-2">
      <h2 className="text-[15px] font-semibold tracking-tight">{title}</h2>
      {hint && <span className="text-[13px] text-muted-foreground">{hint}</span>}
      <div className="ml-auto flex items-center gap-2">{right}</div>
    </div>
  )
}

type ButtonProps = ComponentProps<"button"> & { variant?: "primary" | "ghost" | "outline" | "danger"; size?: "sm" | "md" }

export function Button({ variant = "outline", size = "md", className, ...props }: ButtonProps) {
  return (
    <button
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-full font-medium transition-[background,box-shadow,transform,opacity] active:scale-[0.97] disabled:pointer-events-none disabled:opacity-40",
        size === "sm" ? "h-8 px-3 text-[13px]" : "h-10 px-4 text-sm",
        variant === "primary" &&
          "bg-gradient-to-b from-[#ff6c33] to-[#ef4a10] text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.28),0_6px_20px_-8px_rgba(255,91,36,0.7)] hover:brightness-110",
        variant === "outline" && "border border-border bg-card hover:bg-accent",
        variant === "ghost" && "hover:bg-accent",
        variant === "danger" && "border border-border bg-card text-destructive hover:bg-destructive/10",
        className,
      )}
      {...props}
    />
  )
}

export function Badge({ tone = "neutral", className, children }: { tone?: "neutral" | "accent" | "success" | "warning" | "muted"; className?: string; children: ReactNode }) {
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center gap-1 rounded-full px-2.5 text-[12px] font-medium",
        tone === "neutral" && "bg-secondary text-secondary-foreground",
        tone === "accent" && "bg-primary/15 text-primary",
        tone === "success" && "bg-success/15 text-success",
        tone === "warning" && "bg-warning/15 text-warning",
        tone === "muted" && "bg-secondary text-muted-foreground",
        className,
      )}
    >
      {children}
    </span>
  )
}

export function Switch({ checked, onChange, disabled, label }: { checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; label: string }) {
  return (
    <button
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative h-6 w-10 shrink-0 rounded-full border border-border transition-colors disabled:opacity-40",
        checked ? "bg-primary" : "bg-secondary",
      )}
    >
      <span
        className={cn(
          "absolute top-0.5 size-[18px] rounded-full bg-white shadow-sm transition-[left] duration-200",
          checked ? "left-[19px]" : "left-0.5",
        )}
      />
    </button>
  )
}

export function Input({ className, ...props }: ComponentProps<"input">) {
  return (
    <input
      className={cn(
        "h-10 w-full rounded-xl border border-input bg-background px-3.5 text-sm outline-none transition-shadow placeholder:text-muted-foreground/70 focus:ring-2 focus:ring-ring/40",
        className,
      )}
      {...props}
    />
  )
}

export function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return (
    <textarea
      className={cn(
        "min-h-[64px] w-full resize-y rounded-xl border border-input bg-background px-3.5 py-2.5 text-[13px] leading-relaxed outline-none focus:ring-2 focus:ring-ring/40",
        className,
      )}
      {...props}
    />
  )
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="grid gap-1.5">
      <span className="text-[13px] font-medium">{label}</span>
      {children}
      {hint && <span className="text-[12px] text-muted-foreground">{hint}</span>}
    </label>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-2xl border border-dashed border-border px-4 py-8 text-center text-sm text-muted-foreground">{children}</div>
}

export const KIND_LABEL: Record<string, string> = { http: "REST", grpc: "gRPC", native: "Native MCP", thirdparty: "3. parti" }
