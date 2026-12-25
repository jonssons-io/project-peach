import type { BaseUnit } from '@/features/ingredients/api'
import { unitShort } from '@/features/ingredients/labels'

/** The amount for `to` servings, from an amount for `from` servings. */
export function scaleAmount(amount: number, from: number, to: number): number {
  if (from <= 0) return amount
  return (amount * to) / from
}

/**
 * Rounds an amount the way it's read in a kitchen: grams and millilitres
 * to whole numbers (one decimal under 10), pieces to the nearest half, and
 * never down to nothing.
 */
export function roundAmount(amount: number, unit: BaseUnit): number {
  if (amount <= 0) return 0
  if (unit === 'pieces') return Math.max(0.5, Math.round(amount * 2) / 2)
  if (amount >= 10) return Math.round(amount)
  return Math.max(0.1, Math.round(amount * 10) / 10)
}

const decimal = new Intl.NumberFormat('sv-SE', {
  maximumFractionDigits: 1
})

/** A rounded amount as text: "1,5", "250", and halves of pieces as "1½". */
export function formatNumber(amount: number, unit: BaseUnit): string {
  const rounded = roundAmount(amount, unit)
  if (unit === 'pieces') {
    const whole = Math.floor(rounded)
    const half = rounded - whole === 0.5
    if (!half) return whole.toString()
    return whole === 0 ? '½' : `${whole}½`
  }
  return decimal.format(rounded)
}

/** A rounded amount with its unit: "250 g", "1½ st". */
export function formatAmount(amount: number, unit: BaseUnit): string {
  return `${formatNumber(amount, unit)} ${unitShort(unit)}`
}

/** Servings as text, with one decimal when a side's don't come out even. */
export function formatServingCount(servings: number): string {
  return decimal.format(servings)
}

/**
 * Reads an amount typed in the form, with a decimal comma or point.
 * Undefined unless it's a number.
 */
export function parseAmount(text: string): number | undefined {
  const trimmed = text.trim().replace(',', '.')
  if (!/^\d+(\.\d+)?$/.test(trimmed)) return undefined
  return Number(trimmed)
}

/** An amount as the form shows it, with a decimal comma. */
export function amountText(amount: number): string {
  return amount.toString().replace('.', ',')
}
