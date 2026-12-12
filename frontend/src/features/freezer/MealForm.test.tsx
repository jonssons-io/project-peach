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
import { REC_KOTTFARSSAS, REC_SOPPA, REC_WRAPS } from '@/api/mock-ids'
import type { Recipe } from '@/features/recipes/api'
import { MealForm, type MealFormProps, type MealFormValues } from './MealForm'
import type { FreezerMeal } from './meals-api'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ to, children }: { to: string; children: ReactNode }) => (
    <a href={to}>{children}</a>
  )
}))

function recipe(
  id: string,
  name: string,
  overrides: Partial<Recipe> = {}
): Recipe {
  return {
    id,
    name,
    servings: 4,
    cookingMinutes: 30,
    lines: [],
    instructions: null,
    sourceUrl: null,
    leftoverFriendly: false,
    freezable: true,
    isSide: false,
    sides: [],
    specialTags: [],
    mainProteinIngredientId: null,
    emoji: null,
    ...overrides
  }
}

const recipes: Recipe[] = [
  recipe(REC_SOPPA, 'Soppa', {
    servings: 2
  }),
  recipe(REC_KOTTFARSSAS, 'Köttfärssås', {
    servings: 6
  }),
  recipe(REC_WRAPS, 'Baconwraps', {
    freezable: false
  })
]

function renderForm(props: Partial<MealFormProps> = {}) {
  const onSubmit = vi
    .fn<(values: MealFormValues) => Promise<void>>()
    .mockResolvedValue()
  render(
    <MealForm
      recipes={recipes}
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

function save() {
  fireEvent.click(
    screen.getByRole('button', {
      name: 'Spara'
    })
  )
}

afterEach(cleanup)

describe('MealForm', () => {
  it('offers only freezable recipes, A–Ö', () => {
    renderForm()
    const options = Array.from(
      screen.getByLabelText(/^Recept/).querySelectorAll('option')
    ).map((o) => o.textContent)
    expect(options).toEqual([
      'Välj recept',
      'Köttfärssås',
      'Soppa'
    ])
  })

  it("starts from the preselected recipe's servings", () => {
    renderForm({
      initialRecipeId: REC_KOTTFARSSAS
    })
    expect(
      (screen.getByLabelText(/^Portioner/) as HTMLInputElement).value
    ).toBe('6')
  })

  it("follows the chosen recipe's servings until they're typed", async () => {
    renderForm()
    change(/^Recept/, REC_SOPPA)
    const servings = screen.getByLabelText(/^Portioner/) as HTMLInputElement
    await waitFor(() => expect(servings.value).toBe('2'))
    change(/^Portioner/, '3')
    change(/^Recept/, REC_KOTTFARSSAS)
    expect(servings.value).toBe('3')
  })

  it('adds several identical boxes', async () => {
    const { onSubmit } = renderForm({
      initialRecipeId: REC_KOTTFARSSAS
    })
    change(/^Portioner/, '2')
    change(/^Antal lådor/, '3')
    save()
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        input: {
          recipeId: REC_KOTTFARSSAS,
          servings: 2
        },
        count: 3
      })
    )
  })

  it('asks for a recipe before saving', async () => {
    const { onSubmit } = renderForm()
    save()
    expect(
      await screen.findByText('Välj vilken rätt som ska i frysen.')
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('edits the servings of one meal, without a count', async () => {
    const meal: FreezerMeal = {
      id: 'm1',
      recipeId: REC_KOTTFARSSAS,
      servings: 4,
      addedOn: '2026-11-01',
      plannedFor: null,
      plannedFrom: null
    }
    const { onSubmit } = renderForm({
      meal
    })
    expect(screen.queryByLabelText(/^Antal lådor/)).toBeNull()
    change(/^Portioner/, '1')
    save()
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        input: {
          recipeId: REC_KOTTFARSSAS,
          servings: 1
        },
        count: 1
      })
    )
  })

  it('keeps the recipe of an edited meal that is no longer freezable', () => {
    renderForm({
      meal: {
        id: 'm2',
        recipeId: REC_WRAPS,
        servings: 2,
        addedOn: '2026-11-01',
        plannedFor: null,
        plannedFrom: null
      }
    })
    expect((screen.getByLabelText(/^Recept/) as HTMLSelectElement).value).toBe(
      REC_WRAPS
    )
  })

  it('points to the recipes when none is freezable', () => {
    renderForm({
      recipes: [
        recipes[2]
      ]
    })
    expect(
      screen.getByRole('link', {
        name: 'Till recepten'
      })
    ).toBeTruthy()
  })
})
