import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

// Standart shadcn tanımı (registry'nin eklediği "cn" paketi yerine; aynı API)
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
