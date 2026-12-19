// @vitest-environment jsdom
import { QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { seedData } from '@/features/ingredients/mock-api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { createQueryClient } from '@/integrations/tanstack-query/root-provider'
import { type MockBackend, serveMockBackend } from '@/test/mock-backend'
import { tk } from '@/test/tk'
import { eventKindLabel } from './events'
import { SlotPickerDrawer } from './SlotPickerDrawer'

let backend: MockBackend

beforeEach(async () => {
  vi.useFakeTimers({
    toFake: [
      'Date'
    ]
  })
  vi.setSystemTime(new Date(2026, 11, 13, 12))
  backend = await serveMockBackend()
})

afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

function renderDay() {
  const { ingredients, proteinFamilies } = seedData()
  render(
    <QueryClientProvider client={createQueryClient()}>
      <SlotPickerDrawer
        open
        onOpenChange={vi.fn()}
        days={[]}
        date="2026-12-15"
        recipes={seedRecipes()}
        ingredients={ingredients}
        proteinFamilies={proteinFamilies}
      />
    </QueryClientProvider>
  )
}

describe('SlotPickerDrawer on a day outside a plan (#136)', () => {
  it('lets a recipe be picked on an ordinary day', async () => {
    renderDay()
    const list = await screen.findByRole('list', {
      name: tk('planForms.slotPicker.listLabel')
    })
    await waitFor(() =>
      expect((list.querySelector('button') as HTMLButtonElement).disabled).toBe(
        false
      )
    )
    expect(
      screen.queryByText(
        tk('planForms.slotPicker.dayBlocked', {
          kind: eventKindLabel('noDinner')
        })
      )
    ).toBeNull()
  })

  it('says why a no-dinner day takes no dinner, and disables picking', async () => {
    await backend.send('POST', '/api/v1/events', {
      date: '2026-12-15',
      kind: 'noDinner',
      note: null
    })
    renderDay()
    expect(
      await screen.findByText(
        tk('planForms.slotPicker.dayBlocked', {
          kind: eventKindLabel('noDinner')
        })
      )
    ).toBeTruthy()
    const list = await screen.findByRole('list', {
      name: tk('planForms.slotPicker.listLabel')
    })
    expect((list.querySelector('button') as HTMLButtonElement).disabled).toBe(
      true
    )
  })
})
