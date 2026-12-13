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
import { unitShort } from '@/features/ingredients/labels'
import { familyLabel } from '@/features/ingredients/ProteinFamilyField'
import { tk } from '@/test/tk'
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
const sidePicker = () => control(tk('recipes.form.sides.label'))

function sideOptions() {
  return within(
    screen.getByRole('listbox', {
      name: tk('recipes.sidePicker.listLabel')
    })
  )
    .getAllByRole('option')
    .map((option) => option.textContent)
}

const save = () =>
  fireEvent.click(
    screen.getByRole('button', {
      name: tk('common.save')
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
    expect(control(tk('recipes.form.servings.label')).value).toBe('6')
  })

  it('does not save without a name, time, ingredient and amount', async () => {
    const { onSubmit } = renderForm()
    save()
    expect(
      await screen.findByText(tk('recipes.form.name.required'))
    ).toBeTruthy()
    expect(
      screen.getByText(
        tk('recipes.form.cookingMinutes.invalid', {
          min: 1,
          max: 600
        })
      )
    ).toBeTruthy()
    expect(
      screen.getByText(tk('recipes.form.line.ingredientRequired'))
    ).toBeTruthy()
    expect(screen.getByText(tk('recipes.form.line.amountInvalid'))).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('picks an ingredient by typing and saves the amount', async () => {
    const { onSubmit } = renderForm()
    type(control(tk('recipes.form.name.label')), ' Pasta carbonara ')
    type(control(tk('recipes.form.cookingMinutes.label')), '25')
    const picker = control(tk('recipes.form.line.ingredientLabel'))
    fireEvent.focus(picker)
    type(picker, 'bac')
    fireEvent.keyDown(picker, {
      key: 'Enter'
    })
    expect(picker.value).toBe('Bacon')
    // The amount field shows the ingredient's unit.
    expect(screen.getByText(unitShort('g'))).toBeTruthy()
    type(control(tk('recipes.form.line.amountLabel')), '1,5')
    fireEvent.click(control(tk('recipes.form.leftoverFriendly.label')))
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
    const picker = control(tk('recipes.form.line.ingredientLabel'))
    fireEvent.focus(picker)
    type(picker, 'Parmesan')
    const listbox = screen.getByRole('listbox')
    expect(
      within(listbox).getByRole('option', {
        name: tk('recipes.newIngredientOption.named', {
          name: 'Parmesan'
        })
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
        name: tk('recipes.form.lines.add')
      })
    )
    const pickers = screen.getAllByLabelText(
      new RegExp(`^${tk('recipes.form.line.ingredientLabel')}[*]?$`)
    )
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
    type(control(tk('recipes.form.name.label')), 'baconwraps ')
    save()
    expect(
      await screen.findByText(
        tk('recipes.errors.duplicateName', {
          name: 'baconwraps'
        })
      )
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('keeps instructions and the link within the contract limits (#140)', async () => {
    const { onSubmit } = renderForm({
      recipe: recipe('rec', 'Gräddsås')
    })
    type(control(tk('recipes.form.instructions.label')), 'x'.repeat(10_001))
    type(
      control(tk('recipes.form.sourceUrl.label')),
      `https://recept.se/${'x'.repeat(2000)}`
    )
    save()
    expect(
      await screen.findByText(tk('recipes.form.instructions.tooLong'))
    ).toBeTruthy()
    expect(
      screen.getByText(
        tk('recipes.form.sourceUrl.tooLong', {
          max: 2000
        })
      )
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('shows why the last save failed', () => {
    const saveError = tk('recipes.errors.duplicateName', {
      name: 'Tacos'
    })
    renderForm({
      saveError
    })
    expect(screen.getByRole('alert').textContent).toBe(saveError)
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
    expect(control(tk('recipes.form.line.amountLabel')).value).toBe('2,5')
    type(control(tk('recipes.form.sourceUrl.label')), 'recept.se')
    save()
    expect(
      await screen.findByText(tk('recipes.form.sourceUrl.invalid'))
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('offers ingredients and side recipes, but not mains', () => {
    renderForm()
    fireEvent.focus(sidePicker())
    const names = sideOptions()
    expect(names).toContain(
      `Bearnaisesås${tk('recipes.sidePicker.kindRecipe')}`
    )
    expect(names).toContain(`Coleslaw${tk('recipes.sidePicker.kindRecipe')}`)
    expect(names).toContain(`Bacon${tk('recipes.sidePicker.kindIngredient')}`)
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
      name: tk('recipes.sidePicker.pickedLabel')
    })
    fireEvent.click(
      within(chips).getByRole('button', {
        name: tk('recipes.sidePicker.remove', {
          name: 'Tortillabröd'
        })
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
        name: tk('recipes.sidePicker.pickedLabel')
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
    expect(kind(tk('recipes.form.kinds.main.label')).checked).toBe(true)
    fireEvent.click(kind(tk('recipes.form.kinds.side.label')))
    expect(
      screen.queryByRole('combobox', {
        name: tk('recipes.form.sides.label')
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
    expect(sideOptions()).toContain(
      tk('recipes.newIngredientOption.named', {
        name: 'Ris'
      })
    )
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
      expect(
        screen.getByText(
          tk('recipes.form.line.proteinWithFamily', {
            family: familyLabel(families[1])
          })
        )
      ).toBeTruthy()
      expect(
        screen.queryByRole('radio', {
          name: new RegExp(tk('recipes.form.mainProtein.label'))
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
          name: new RegExp(`^${tk('recipes.form.mainProtein.label')}`)
        })
      ).toHaveLength(2)
      save()
      expect(
        await screen.findByText(tk('recipes.form.mainProtein.required'))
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
      const tagBox = control(tk('recipes.specialTags.label'))
      type(tagBox, 'Midsommar')
      fireEvent.keyDown(tagBox, {
        key: 'Enter'
      })
      expect(
        screen.getByText(
          tk('recipes.specialTags.tooMany', {
            max: 20
          })
        )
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
      const tagBox = control(tk('recipes.specialTags.label'))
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
          name: tk('recipes.specialTags.addTag', {
            tag: 'Fest'
          })
        })
      ).toBeNull()
      fireEvent.click(
        screen.getByRole('button', {
          name: tk('recipes.specialTags.addTag', {
            tag: 'Kräftskiva'
          })
        })
      )
      fireEvent.click(
        screen.getByRole('button', {
          name: tk('recipes.specialTags.removeTag', {
            tag: 'Midsommar'
          })
        })
      )
      // The default emoji is the main protein family's.
      expect(
        screen.getByRole('button', {
          name: tk('recipes.emojiField.defaultLabel', {
            label: 'Nöt'
          })
        })
      ).toHaveProperty('ariaPressed', 'true')
      fireEvent.click(
        screen.getByRole('button', {
          name: tk('recipes.emojiField.dishes.pasta')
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
