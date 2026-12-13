import { createInstance } from 'i18next'
import { describe, expect, it } from 'vitest'
import sv from './sv.json'

// Other tests run without a locale and assert on keys. This one loads the
// real Swedish file, to check it works with i18next.
function swedish() {
  const i18n = createInstance()
  void i18n.init({
    resources: {
      sv: {
        translation: sv
      }
    },
    lng: 'sv',
    initAsync: false,
    interpolation: {
      escapeValue: false
    }
  })
  return i18n
}

/** Every text in the file, with its key path. */
function texts(
  node: unknown,
  path = ''
): [
  string,
  unknown
][] {
  if (typeof node !== 'object' || node === null) {
    return [
      [
        path,
        node
      ]
    ]
  }
  return Object.entries(node).flatMap(([key, value]) =>
    texts(value, path ? `${path}.${key}` : key)
  )
}

describe('the Swedish locale', () => {
  it('has a text for every key', () => {
    const empty = texts(sv).filter(
      ([, text]) => typeof text !== 'string' || text === ''
    )
    expect(empty).toEqual([])
  })

  it('has both plural forms for every plural key', () => {
    const keys = new Set(texts(sv).map(([key]) => key))
    const unpaired = [
      ...keys
    ].filter(
      (key) =>
        (key.endsWith('_one') && !keys.has(key.replace(/_one$/, '_other'))) ||
        (key.endsWith('_other') && !keys.has(key.replace(/_other$/, '_one')))
    )
    expect(unpaired).toEqual([])
  })

  it('picks the plural form and formats numbers the Swedish way', () => {
    const { t } = swedish()
    expect(
      t('freezer.servings', {
        count: 1
      })
    ).toBe('1 portion')
    expect(
      t('freezer.servings', {
        count: 1500
      })
    ).toBe('1 500 portioner')
  })
})
