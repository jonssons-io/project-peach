import type { ParseKeys } from 'i18next'

const I18NEXT_OPTIONS = new Set([
  'lng',
  'lngs',
  'ns',
  'defaultValue',
  'returnObjects',
  'returnDetails',
  'joinArrays',
  'postProcess',
  'interpolation',
  'keySeparator',
  'nsSeparator',
  'context',
  'replace'
])

/**
 * What `t(key, values)` returns in tests, where no locale is loaded: the
 * key, followed by its values if it has any.
 *
 *   tk('common.retry')                  → 'common.retry'
 *   tk('freezer.servings', { count: 4 }) → 'freezer.servings {"count":4}'
 */
export function tk(key: ParseKeys, values?: Record<string, unknown>): string {
  const shown = Object.fromEntries(
    Object.entries(values ?? {}).filter(
      ([name, value]) => !I18NEXT_OPTIONS.has(name) && value !== undefined
    )
  )
  return Object.keys(shown).length > 0
    ? `${key} ${JSON.stringify(shown)}`
    : key
}
