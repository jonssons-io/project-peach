// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Ingredient } from '@/features/ingredients/api'
import type { Recipe, RecipeInput } from './api'
import { RecipeForm, type RecipeFormProps } from './RecipeForm'

const ingredient = (
  id: string,
  name: string,
  baseUnit: Ingredient['baseUnit']
): Ingredient => ({
  id,
  name,
  storeCategoryId: 'cat',
  baseUnit,
  fresh: false,
  canBeFrozen: false,
  freezerMode: null,
  thawDaysAhead: null,
  isProtein: false,
  proteinFamilyId: null
})

const ingredients = [
  ingredient('ing-bacon', 'Bacon', 'g'),
  ingredient('ing-gradde', 'Grädde', 'ml'),
  ingredient('ing-tortilla', 'Tortillabröd', 'pieces')
]

function renderForm(props: Partial<RecipeFormProps> = {}) {
  const onSubmit = vi
    .fn<(input: RecipeInput) => Promise<void>>()
    .mockResolvedValue()
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RecipeForm
        ingredients={ingredients}
        defaultServings={4}
        onSubmit={onSubmit}
        onCancel={() => {}}
        {...props}
      />
    </QueryClientProvider>
  )
  return {
    onSubmit
  }
}

function control(label: string) {
  return screen.getByLabelText(new RegExp(`^${label}[*]?$`)) as HTMLInputElement
}

function type(element: HTMLElement, value: string) {
  fireEvent.change(element, {
    target: {
      value
    }
  })
}

const save = () =>
  fireEvent.click(
    screen.getByRole('button', {
      name: 'Spara'
    })
  )

afterEach(() => {
  cleanup()
})

describe('RecipeForm', () => {
  it('starts a new recipe at the household default servings', () => {
    renderForm({
      defaultServings: 6
    })
    expect(control('Portioner').value).toBe('6')
  })

  it('does not save without a name, time, ingredient and amount', async () => {
    const { onSubmit } = renderForm()
    save()
    expect(await screen.findByText('Fyll i ett namn.')).toBeTruthy()
    expect(screen.getByText('Ange minuter, 1–600.')).toBeTruthy()
    expect(
      screen.getByText(
        'Välj en ingrediens i listan, eller lägg till den som ny.'
      )
    ).toBeTruthy()
    expect(
      screen.getByText('Ange en mängd över 0, t.ex. 250 eller 1,5.')
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('picks an ingredient by typing and saves the amount', async () => {
    const { onSubmit } = renderForm()
    type(control('Namn'), ' Pasta carbonara ')
    type(control('Tillagningstid'), '25')
    const picker = screen.getByRole('combobox') as HTMLInputElement
    fireEvent.focus(picker)
    type(picker, 'bac')
    fireEvent.keyDown(picker, {
      key: 'Enter'
    })
    expect(picker.value).toBe('Bacon')
    // The amount field shows the ingredient's unit.
    expect(screen.getByText('g')).toBeTruthy()
    type(control('Mängd'), '1,5')
    fireEvent.click(control('Restvänlig'))
    save()

    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.calls[0][0]).toEqual({
      name: 'Pasta carbonara',
      servings: 4,
      cookingMinutes: 25,
      lines: [
        {
          ingredientId: 'ing-bacon',
          amount: 1.5
        }
      ],
      instructions: null,
      sourceUrl: null,
      leftoverFriendly: true,
      freezable: false
    })
  })

  it('offers to add an ingredient that is not in the list', () => {
    renderForm()
    const picker = screen.getByRole('combobox') as HTMLInputElement
    fireEvent.focus(picker)
    type(picker, 'Parmesan')
    const listbox = screen.getByRole('listbox')
    expect(
      within(listbox).getByRole('option', {
        name: 'Lägg till ”Parmesan” som ny ingrediens'
      })
    ).toBeTruthy()
  })

  it('leaves ingredients on other lines out of the options', () => {
    renderForm({
      recipe: {
        id: 'rec',
        name: 'Wraps',
        servings: 2,
        cookingMinutes: 20,
        lines: [
          {
            ingredientId: 'ing-bacon',
            amount: 140
          }
        ],
        instructions: null,
        sourceUrl: null,
        leftoverFriendly: false,
        freezable: false
      }
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Lägg till ingrediens'
      })
    )
    const pickers = screen.getAllByRole('combobox')
    expect(pickers[0]).toHaveProperty('value', 'Bacon')
    fireEvent.focus(pickers[1])
    const names = within(screen.getByRole('listbox'))
      .getAllByRole('option')
      .map((option) => option.textContent)
    expect(names.some((name) => name?.startsWith('Bacon'))).toBe(false)
    expect(names.some((name) => name?.startsWith('Grädde'))).toBe(true)
  })

  it('fills in a recipe to edit and rejects a link that is not http', async () => {
    const recipe: Recipe = {
      id: 'rec',
      name: 'Gräddsås',
      servings: 4,
      cookingMinutes: 10,
      lines: [
        {
          ingredientId: 'ing-gradde',
          amount: 2.5
        }
      ],
      instructions: 'Koka upp.',
      sourceUrl: null,
      leftoverFriendly: false,
      freezable: true
    }
    const { onSubmit } = renderForm({
      recipe
    })
    expect(control('Mängd').value).toBe('2,5')
    type(control('Källa'), 'recept.se')
    save()
    expect(
      await screen.findByText(
        'Ange en hel länk som börjar med https://, eller lämna tomt.'
      )
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })
})
