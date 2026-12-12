// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ING_BACON, ING_GRADDE, ING_TORTILLA } from '@/api/mock-ids'
import type { Ingredient } from '@/features/ingredients/api'
import type { FreezerPack } from './api'
import { PackForm, type PackFormProps, type PackFormValues } from './PackForm'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ to, children }: { to: string; children: ReactNode }) => (
    <a href={to}>{children}</a>
  )
}))

const base = {
  storeCategoryId: 'cat',
  fresh: false,
  thawDaysAhead: 1,
  isProtein: false,
  proteinFamilyId: null
} as const

const ingredients: Ingredient[] = [
  {
    ...base,
    id: ING_TORTILLA,
    name: 'Tortillabröd',
    baseUnit: 'pieces',
    canBeFrozen: true,
    freezerMode: 'loose'
  },
  {
    ...base,
    id: ING_BACON,
    name: 'Bacon',
    baseUnit: 'g',
    canBeFrozen: true,
    freezerMode: 'wholePack'
  },
  {
    ...base,
    id: ING_GRADDE,
    name: 'Grädde',
    baseUnit: 'ml',
    canBeFrozen: false,
    freezerMode: null,
    thawDaysAhead: null
  }
]

function renderForm(props: Partial<PackFormProps> = {}) {
  const onSubmit = vi
    .fn<(values: PackFormValues) => Promise<void>>()
    .mockResolvedValue()
  render(
    <PackForm
      ingredients={ingredients}
      onSubmit={onSubmit}
      onCancel={() => {}}
      {...props}
    />
  )
  return {
    onSubmit
  }
}

function change(label: RegExp, value: string) {
  fireEvent.change(screen.getByLabelText(label), {
    target: {
      value
    }
  })
}

afterEach(cleanup)

describe('PackForm', () => {
  it('offers only ingredients that can be frozen, A–Ö', () => {
    renderForm()
    const options = Array.from(
      screen.getByLabelText(/^Ingrediens/).querySelectorAll('option')
    ).map((o) => o.textContent)
    expect(options).toEqual([
      'Välj ingrediens',
      'Bacon',
      'Tortillabröd'
    ])
  })

  it('adds several identical packs', async () => {
    const { onSubmit } = renderForm({
      initialIngredientId: ING_BACON
    })
    expect(screen.getByText('g')).toBeTruthy()
    change(/^Storlek/, '500')
    change(/^Antal förpackningar/, '3')
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Spara'
      })
    )
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        input: {
          ingredientId: ING_BACON,
          size: 500
        },
        count: 3
      })
    )
  })

  it('asks for an ingredient and a size before saving', async () => {
    const { onSubmit } = renderForm()
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Spara'
      })
    )
    expect(await screen.findByText('Välj vad som ska i frysen.')).toBeTruthy()
    expect(
      screen.getByText(/^Ange ett heltal mellan 1 och 100\s000\.$/)
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('has no date field: the app sets when a pack was added', () => {
    renderForm()
    expect(screen.queryByLabelText(/^Lades i frysen/)).toBeNull()
  })

  it('edits one pack, without a count', async () => {
    const pack: FreezerPack = {
      id: 'p1',
      ingredientId: ING_TORTILLA,
      size: 8,
      addedOn: '2026-11-01'
    }
    const { onSubmit } = renderForm({
      pack
    })
    expect(screen.queryByLabelText(/^Antal förpackningar/)).toBeNull()
    expect(screen.getByText('Hur mycket som finns i påsen')).toBeTruthy()
    change(/^Storlek/, '6')
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Spara'
      })
    )
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        input: {
          ingredientId: ING_TORTILLA,
          size: 6
        },
        count: 1
      })
    )
  })

  it('points to the ingredients when nothing can be frozen', () => {
    renderForm({
      ingredients: [
        ingredients[2]
      ]
    })
    expect(
      screen.getByRole('link', {
        name: 'Till ingredienserna'
      })
    ).toBeTruthy()
  })
})
