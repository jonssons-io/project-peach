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
import {
  FAM_FLASK,
  FAM_NOT,
  ING_BACON,
  ING_GRADDE,
  ING_NOTFARS,
  ING_TORTILLA,
  REC_BEARNAISE,
  REC_COLESLAW,
  REC_SCHNITZEL,
  REC_WRAPS
} from '@/api/mock-ids'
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
  ingredient(ING_BACON, 'Bacon', 'g'),
  ingredient(ING_GRADDE, 'Grädde', 'ml'),
  ingredient(ING_TORTILLA, 'Tortillabröd', 'pieces')
]

const recipe = (
  id: string,
  name: string,
  extra: Partial<Recipe> = {}
): Recipe => ({
  id,
  name,
  servings: 4,
  cookingMinutes: 20,
  lines: [
    {
      ingredientId: ING_GRADDE,
      amount: 100
    }
  ],
  instructions: null,
  sourceUrl: null,
  leftoverFriendly: false,
  freezable: false,
  isSide: false,
  sides: [],
  specialTags: [],
  mainProteinIngredientId: null,
  emoji: null,
  ...extra
})

const recipes = [
  recipe(REC_COLESLAW, 'Coleslaw', {
    isSide: true
  }),
  recipe(REC_BEARNAISE, 'Bearnaisesås', {
    isSide: true
  }),
  recipe(REC_WRAPS, 'Baconwraps')
]

function renderForm(props: Partial<RecipeFormProps> = {}) {
  const onSubmit = vi
    .fn<(input: RecipeInput) => Promise<void>>()
    .mockResolvedValue()
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RecipeForm
        ingredients={ingredients}
        recipes={recipes}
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

/** The side picker, told apart from the ingredient lines' pickers. */
const sidePicker = () => control('Tillbehör')

function sideOptions() {
  return within(
    screen.getByRole('listbox', {
      name: 'Tillbehör'
    })
  )
    .getAllByRole('option')
    .map((option) => option.textContent)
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
    const picker = control('Ingrediens')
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
          ingredientId: ING_BACON,
          amount: 1.5
        }
      ],
      instructions: null,
      sourceUrl: null,
      leftoverFriendly: true,
      freezable: false,
      isSide: false,
      sides: [],
      specialTags: [],
      mainProteinIngredientId: null,
      emoji: null
    })
  })

  it('offers to add an ingredient that is not in the list', () => {
    renderForm()
    const picker = control('Ingrediens')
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
            ingredientId: ING_BACON,
            amount: 140
          }
        ],
        instructions: null,
        sourceUrl: null,
        leftoverFriendly: false,
        freezable: false,
        isSide: false,
        sides: [],
        specialTags: [],
        mainProteinIngredientId: null,
        emoji: null
      }
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Lägg till ingrediens'
      })
    )
    const pickers = screen.getAllByLabelText(/^Ingrediens[*]?$/)
    expect(pickers[0]).toHaveProperty('value', 'Bacon')
    fireEvent.focus(pickers[1])
    const names = within(screen.getByRole('listbox'))
      .getAllByRole('option')
      .map((option) => option.textContent)
    expect(names.some((name) => name?.startsWith('Bacon'))).toBe(false)
    expect(names.some((name) => name?.startsWith('Grädde'))).toBe(true)
  })

  it('catches a duplicate name before saving, ignoring case (#140)', async () => {
    const { onSubmit } = renderForm()
    type(control('Namn'), 'baconwraps ')
    save()
    expect(
      await screen.findByText(
        'Det finns redan ett recept som heter baconwraps. Välj ett annat namn.'
      )
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('keeps instructions and the link within the contract limits (#140)', async () => {
    const { onSubmit } = renderForm({
      recipe: recipe('rec', 'Gräddsås')
    })
    type(control('Gör så här'), 'x'.repeat(10_001))
    type(control('Källa'), `https://recept.se/${'x'.repeat(2000)}`)
    save()
    expect(
      await screen.findByText('Korta texten till högst 10 000 tecken.')
    ).toBeTruthy()
    expect(
      screen.getByText('Korta länken till högst 2000 tecken.')
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('shows why the last save failed', () => {
    renderForm({
      saveError: 'Det finns redan ett recept som heter Tacos.'
    })
    expect(screen.getByRole('alert').textContent).toBe(
      'Det finns redan ett recept som heter Tacos.'
    )
  })

  it('fills in a recipe to edit and rejects a link that is not http', async () => {
    const editing: Recipe = {
      id: 'rec',
      name: 'Gräddsås',
      servings: 4,
      cookingMinutes: 10,
      lines: [
        {
          ingredientId: ING_GRADDE,
          amount: 2.5
        }
      ],
      instructions: 'Koka upp.',
      sourceUrl: null,
      leftoverFriendly: false,
      freezable: true,
      isSide: false,
      sides: [],
      specialTags: [],
      mainProteinIngredientId: null,
      emoji: null
    }
    const { onSubmit } = renderForm({
      recipe: editing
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

  it('offers ingredients and side recipes, but not mains', () => {
    renderForm()
    fireEvent.focus(sidePicker())
    const names = sideOptions()
    expect(names).toContain('BearnaisesåsRecept')
    expect(names).toContain('ColeslawRecept')
    expect(names).toContain('BaconIngrediens')
    expect(names.some((name) => name?.startsWith('Baconwraps'))).toBe(false)
  })

  it('picks several sides, removes one and saves the rest', async () => {
    const { onSubmit } = renderForm({
      recipe: recipe(REC_SCHNITZEL, 'Schnitzel')
    })
    const picker = sidePicker()
    fireEvent.focus(picker)
    type(picker, 'cole')
    fireEvent.keyDown(picker, {
      key: 'Enter'
    })
    type(picker, 'tortilla')
    fireEvent.keyDown(picker, {
      key: 'Enter'
    })
    type(picker, 'gräd')
    fireEvent.keyDown(picker, {
      key: 'Enter'
    })
    // Picked sides leave the options and the input is cleared.
    expect(picker.value).toBe('')
    expect(sideOptions().some((name) => name?.startsWith('Coleslaw'))).toBe(
      false
    )
    const chips = screen.getByRole('list', {
      name: 'Valda tillbehör'
    })
    fireEvent.click(
      within(chips).getByRole('button', {
        name: 'Ta bort Tortillabröd'
      })
    )
    save()

    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.calls[0][0]).toMatchObject({
      isSide: false,
      sides: [
        {
          kind: 'recipe',
          recipeId: REC_COLESLAW
        },
        {
          kind: 'ingredient',
          ingredientId: ING_GRADDE
        }
      ]
    })
  })

  it('takes off the last side with backspace in the empty input', () => {
    renderForm({
      recipe: recipe(REC_SCHNITZEL, 'Schnitzel', {
        sides: [
          {
            kind: 'ingredient',
            ingredientId: ING_BACON
          }
        ]
      })
    })
    expect(screen.getByText('Bacon')).toBeTruthy()
    fireEvent.keyDown(sidePicker(), {
      key: 'Backspace'
    })
    expect(
      screen.queryByRole('list', {
        name: 'Valda tillbehör'
      })
    ).toBeNull()
  })

  it('saves a side without sides, hiding the side picker', async () => {
    const { onSubmit } = renderForm({
      recipe: recipe(REC_SCHNITZEL, 'Schnitzel', {
        sides: [
          {
            kind: 'recipe',
            recipeId: REC_COLESLAW
          }
        ]
      })
    })
    const kind = (name: string) =>
      screen.getByRole('radio', {
        name: new RegExp(`^${name}`)
      }) as HTMLInputElement
    expect(kind('Huvudrätt').checked).toBe(true)
    fireEvent.click(kind('Tillbehör'))
    expect(
      screen.queryByRole('combobox', {
        name: 'Tillbehör'
      })
    ).toBeNull()
    save()

    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.calls[0][0]).toMatchObject({
      isSide: true,
      sides: []
    })
  })

  it('offers to add an unknown side as a new ingredient', () => {
    renderForm()
    const picker = sidePicker()
    fireEvent.focus(picker)
    type(picker, 'Ris')
    expect(sideOptions()).toContain('Lägg till ”Ris” som ny ingrediens')
  })

  describe('tags, protein and emoji', () => {
    const protein = (
      id: string,
      name: string,
      proteinFamilyId: string
    ): Ingredient => ({
      ...ingredient(id, name, 'g'),
      isProtein: true,
      proteinFamilyId
    })
    const families = [
      {
        id: FAM_FLASK,
        name: 'Fläsk',
        emoji: '🐷'
      },
      {
        id: FAM_NOT,
        name: 'Nöt',
        emoji: '🐮'
      }
    ]
    const proteinIngredients = [
      protein(ING_BACON, 'Bacon', FAM_FLASK),
      protein(ING_NOTFARS, 'Nötfärs', FAM_NOT),
      ingredient(ING_GRADDE, 'Grädde', 'ml')
    ]
    const sauce: Recipe = {
      id: 'rec',
      name: 'Köttfärssås',
      servings: 4,
      cookingMinutes: 30,
      lines: [
        {
          ingredientId: ING_NOTFARS,
          amount: 500
        },
        {
          ingredientId: ING_GRADDE,
          amount: 100
        }
      ],
      instructions: null,
      sourceUrl: null,
      leftoverFriendly: false,
      freezable: false,
      isSide: false,
      sides: [],
      specialTags: [],
      mainProteinIngredientId: ING_NOTFARS,
      emoji: null
    }

    it('shows the family on the protein line, and saves it as the main one', async () => {
      const { onSubmit } = renderForm({
        recipe: sauce,
        ingredients: proteinIngredients,
        families
      })
      expect(screen.getByText('Protein · 🐮 Nöt')).toBeTruthy()
      expect(
        screen.queryByRole('radio', {
          name: /Huvudprotein/
        })
      ).toBeNull()
      save()
      await waitFor(() => expect(onSubmit).toHaveBeenCalled())
      expect(onSubmit.mock.calls[0][0].mainProteinIngredientId).toBe(
        ING_NOTFARS
      )
    })

    it('asks for the main protein when there are several', async () => {
      const { onSubmit } = renderForm({
        recipe: {
          ...sauce,
          lines: [
            ...sauce.lines,
            {
              ingredientId: ING_BACON,
              amount: 140
            }
          ],
          mainProteinIngredientId: null
        },
        ingredients: proteinIngredients,
        families
      })
      expect(
        screen.getAllByRole('radio', {
          name: /^Huvudprotein/
        })
      ).toHaveLength(2)
      save()
      expect(
        await screen.findByText(
          'Markera vilket protein receptet planeras efter.'
        )
      ).toBeTruthy()
      expect(onSubmit).not.toHaveBeenCalled()

      fireEvent.click(
        screen.getByRole('radio', {
          name: /Nötfärs/
        })
      )
      save()
      await waitFor(() => expect(onSubmit).toHaveBeenCalled())
      expect(onSubmit.mock.calls[0][0].mainProteinIngredientId).toBe(
        ING_NOTFARS
      )
    })

    it('takes at most 20 special tags (#140)', () => {
      renderForm({
        recipe: recipe('rec', 'Gräddsås', {
          specialTags: Array.from(
            {
              length: 20
            },
            (_, i) => `Tagg ${i + 1}`
          )
        })
      })
      const tagBox = control('Specialtaggar')
      type(tagBox, 'Midsommar')
      fireEvent.keyDown(tagBox, {
        key: 'Enter'
      })
      expect(
        screen.getByText('Ett recept kan ha högst 20 taggar. Ta bort en först.')
      ).toBeTruthy()
      expect(screen.queryByText('Midsommar')).toBeNull()
    })

    it('adds special tags by typing or tapping a used one, and an emoji', async () => {
      const { onSubmit } = renderForm({
        recipe: sauce,
        ingredients: proteinIngredients,
        families,
        knownTags: [
          'Fest',
          'Kräftskiva'
        ]
      })
      const tagBox = control('Specialtaggar')
      type(tagBox, ' Midsommar ')
      fireEvent.keyDown(tagBox, {
        key: 'Enter'
      })
      // A known tag typed in another case keeps the household's spelling.
      type(tagBox, 'fest')
      fireEvent.keyDown(tagBox, {
        key: 'Enter'
      })
      expect(
        screen.queryByRole('button', {
          name: 'Lägg till taggen Fest'
        })
      ).toBeNull()
      fireEvent.click(
        screen.getByRole('button', {
          name: 'Lägg till taggen Kräftskiva'
        })
      )
      fireEvent.click(
        screen.getByRole('button', {
          name: 'Ta bort taggen Midsommar'
        })
      )
      // The default emoji is the main protein family's.
      expect(
        screen.getByRole('button', {
          name: 'Standard: Nöt'
        })
      ).toHaveProperty('ariaPressed', 'true')
      fireEvent.click(
        screen.getByRole('button', {
          name: 'Pasta'
        })
      )
      save()
      await waitFor(() => expect(onSubmit).toHaveBeenCalled())
      expect(onSubmit.mock.calls[0][0]).toMatchObject({
        specialTags: [
          'Fest',
          'Kräftskiva'
        ],
        emoji: '🍝'
      })
    })
  })
})
