// @vitest-environment jsdom

import { afterEach, expect, it } from 'vitest'
import { createSettingsMockHandler } from './mock-api'
import { DEFAULT_SETTINGS } from './settings'

afterEach(() => localStorage.clear())

it('keeps the saved favourite gap when the body leaves it out (#328)', async () => {
  const handle = createSettingsMockHandler()
  const save = async (body: object) =>
    (
      await handle(
        new Request('http://localhost/api/v1/settings', {
          method: 'PUT',
          body: JSON.stringify(body)
        })
      )
    )?.json()
  const { favouriteRecipeGapDays: _left, ...without } = DEFAULT_SETTINGS
  expect((await save(without)).favouriteRecipeGapDays).toBe(14)
  await save({
    ...without,
    favouriteRecipeGapDays: 5
  })
  expect((await save(without)).favouriteRecipeGapDays).toBe(5)
})
