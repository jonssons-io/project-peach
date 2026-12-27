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
import { unitShort } from '@/features/ingredients/labels'
import { tk } from '@/test/tk'
import type { FreezerPack } from './api'
import {
  MAX_PACK_SIZE,
  PackForm,
  type PackFormProps,
  type PackFormValues
} from './PackForm'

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
    unused: null,
    ...base,
    id: ING_TORTILLA,
    name: 'Tortillabröd',
    baseUnit: 'pieces',
    canBeFrozen: true,
    freezerMode: 'loose'
  },
  {
    unused: null,
    ...base,
    id: ING_BACON,
    name: 'Bacon',
    baseUnit: 'g',
    canBeFrozen: true,
    freezerMode: 'wholePack'
  },
  {
    unused: null,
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

/** Matches a field's label, which may be followed by a required mark. */
function startsWith(text: string) {
  return new RegExp(`^${text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`)
}

const INGREDIENT = startsWith(tk('freezer.packForm.ingredientLabel'))
const SIZE = startsWith(tk('freezer.packForm.sizeLabel'))
const COUNT = startsWith(tk('freezer.packForm.countLabel'))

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
      screen.getByLabelText(INGREDIENT).querySelectorAll('option')
    ).map((o) => o.textContent)
    expect(options).toEqual([
      tk('freezer.packForm.ingredientPlaceholder'),
      'Bacon',
      'Tortillabröd'
    ])
  })

  it('adds several identical packs', async () => {
    const { onSubmit } = renderForm({
      initialIngredientId: ING_BACON
    })
    expect(screen.getByText(unitShort('g'))).toBeTruthy()
    change(SIZE, '500')
    change(COUNT, '3')
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.save')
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
        name: tk('common.save')
      })
    )
    expect(
      await screen.findByText(tk('freezer.packForm.ingredientRequired'))
    ).toBeTruthy()
    expect(
      screen.getByText(
        tk('freezer.form.wholeNumber', {
          min: 1,
          max: MAX_PACK_SIZE.toLocaleString('sv')
          // getByText reads the non-breaking space as a plain one.
        }).replace(/\s/g, ' ')
      )
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('has no date field: the app sets when a pack was added', () => {
    renderForm()
    expect(document.querySelector('input[type="date"]')).toBeNull()
    // Only the ingredient, size and count fields.
    expect(document.querySelectorAll('input, select')).toHaveLength(3)
  })

  it('edits one pack, without a count', async () => {
    const pack: FreezerPack = {
      heldAmount: 0,
      id: 'p1',
      ingredientId: ING_TORTILLA,
      size: 8,
      addedOn: '2026-11-01'
    }
    const { onSubmit } = renderForm({
      pack
    })
    expect(screen.queryByLabelText(COUNT)).toBeNull()
    expect(
      screen.getByText(tk('freezer.packForm.sizeHintLooseEdit'))
    ).toBeTruthy()
    change(SIZE, '6')
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.save')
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
        name: tk('freezer.packForm.toIngredients')
      })
    ).toBeTruthy()
  })
})
