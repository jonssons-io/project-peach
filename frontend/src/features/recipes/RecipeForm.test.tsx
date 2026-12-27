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
import type {
  IngredientLineDraft,
  Recipe,
  RecipeDraft,
  RecipeInput
} from './api'
import { emptyDraft } from './import'
import { RecipeForm, type RecipeFormProps } from './RecipeForm'
import type { RecipeStep } from './steps'

const ingredient = (
  id: string,
  name: string,
  baseUnit: Ingredient['baseUnit']
): Ingredient => ({
  unused: null,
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
  unused: false,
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
  favourite: false,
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

/** A list's side picker, told apart from the ingredient lines' pickers. */
const sidePicker = (list: 'always' | 'varied' = 'always') =>
  control(tk(`recipes.form.sides.${list}.label`))

/** The rows of the sides picked in a list, by name. */
const sideRow = (list: 'always' | 'varied', name: string) => {
  const row = within(
    screen.getByRole('list', {
      name: tk(`recipes.form.sides.${list}.picked`)
    })
  )
    .getAllByRole('listitem')
    .find((item) => item.textContent?.startsWith(name))
  if (!row) throw new Error(`no row for ${name}`)
  return {
    input: within(row).getByRole('textbox') as HTMLInputElement,
    remove: within(row).getByRole('button', {
      name: tk('recipes.sidePicker.remove', {
        name
      })
    })
  }
}

function pickSide(list: 'always' | 'varied', name: string) {
  const picker = sidePicker(list)
  fireEvent.focus(picker)
  type(picker, name)
  fireEvent.keyDown(picker, {
    key: 'Enter'
  })
}

function sideOptions() {
  return within(
    screen.getByRole('listbox', {
      name: tk('recipes.sidePicker.listLabel')
    })
  )
    .getAllByRole('option')
    .map((option) => option.textContent)
}

/** Opens a step from the step bar (#356). */
const openStep = (step: RecipeStep) => fireEvent.click(stepButton(step))

const stepButton = (step: RecipeStep) =>
  within(
    screen.getByRole('navigation', {
      name: tk('recipes.form.steps.label')
    })
  ).getByRole('button', {
    name: new RegExp(`^${tk(`recipes.form.steps.${step}.name`)}`)
  })

const isIncomplete = (step: RecipeStep) =>
  within(stepButton(step)).queryByText(tk('recipes.form.steps.incomplete')) !==
  null

/** One of the Nej/Ja buttons of a question. */
const answer = (question: string, yes: boolean) =>
  within(
    screen.getByRole('group', {
      name: question
    })
  ).getByRole('radio', {
    name: yes ? tk('common.yes') : tk('common.no')
  }) as HTMLInputElement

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
          min: 0,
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
    openStep('ingredients')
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
    openStep('planning')
    fireEvent.click(answer(tk('recipes.form.favourite.label'), true))
    fireEvent.click(answer(tk('recipes.form.leftoverFriendly.label'), true))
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
      favourite: true,
      sides: [],
      specialTags: [],
      mainProteinIngredientId: null,
      emoji: null
    })
  })

  it('offers to add an ingredient that is not in the list', () => {
    renderForm()
    openStep('ingredients')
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
        unused: false,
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
        favourite: false,
        sides: [],
        specialTags: [],
        mainProteinIngredientId: null,
        emoji: null
      }
    })
    openStep('ingredients')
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
      unused: false,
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
      favourite: false,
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
    openStep('sides')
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
    openStep('sides')
    pickSide('always', 'cole')
    pickSide('always', 'tortilla')
    fireEvent.blur(sidePicker('always'))
    pickSide('varied', 'gräd')
    // The added side stays in the open list, marked as added (#356).
    const added = () =>
      sideOptions().filter((name) =>
        name?.includes(tk('recipes.sidePicker.added'))
      )
    expect(added()).toHaveLength(1)
    expect(added()[0]).toContain('Grädde')
    // Tapping it again doesn't add it twice.
    fireEvent.click(
      screen.getByRole('option', {
        name: /^Grädde/
      })
    )
    fireEvent.blur(sidePicker('varied'))
    expect(sidePicker('varied').value).toBe('')
    // A side in one list isn't offered in the other.
    const offered = (list: 'always' | 'varied', name: string) => {
      type(sidePicker(list), name)
      const found = screen
        .queryAllByRole('option')
        .some((option) => option.textContent?.startsWith(name))
      type(sidePicker(list), '')
      fireEvent.blur(sidePicker(list))
      return found
    }
    expect(offered('varied', 'Coleslaw')).toBe(false)
    expect(offered('always', 'Grädde')).toBe(false)
    fireEvent.click(sideRow('always', 'Tortillabröd').remove)
    type(sideRow('varied', 'Grädde').input, '1,5')
    save()

    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.calls[0][0]).toMatchObject({
      isSide: false,
      favourite: false,
      sides: [
        {
          kind: 'recipe',
          recipeId: REC_COLESLAW,
          always: true,
          servings: null
        },
        {
          kind: 'ingredient',
          ingredientId: ING_GRADDE,
          always: false,
          amount: 1.5
        }
      ]
    })
  })

  it('fills a side recipe’s servings with the main’s until changed by hand (#338)', async () => {
    const { onSubmit } = renderForm({
      recipe: recipe(REC_SCHNITZEL, 'Schnitzel')
    })
    openStep('sides')
    pickSide('always', 'cole')
    pickSide('always', 'bearn')
    expect(sideRow('always', 'Coleslaw').input.value).toBe('4')
    type(sideRow('always', 'Coleslaw').input, '5')
    type(
      screen.getAllByLabelText(
        new RegExp(`^${tk('recipes.form.servings.label')}`)
      )[0],
      '3'
    )
    expect(sideRow('always', 'Coleslaw').input.value).toBe('5')
    expect(sideRow('always', 'Bearnaisesås').input.value).toBe('3')
    save()

    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(
      onSubmit.mock.calls[0][0].sides.map(
        (side) => side.kind === 'recipe' && side.servings
      )
    ).toEqual([
      5,
      null
    ])
  })

  it('asks for the amount of a side saved before sides had one (#338)', async () => {
    const { onSubmit } = renderForm({
      recipe: recipe(REC_SCHNITZEL, 'Schnitzel', {
        sides: [
          {
            kind: 'ingredient',
            ingredientId: ING_BACON,
            always: false,
            amount: null
          }
        ]
      })
    })
    openStep('sides')
    save()
    expect(
      await screen.findByText(tk('recipes.form.line.amountInvalid'))
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
    type(sideRow('varied', 'Bacon').input, '140')
    save()
    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
  })

  it('saves a side without sides, hiding the side picker', async () => {
    const { onSubmit } = renderForm({
      recipe: recipe(REC_SCHNITZEL, 'Schnitzel', {
        sides: [
          {
            kind: 'recipe',
            recipeId: REC_COLESLAW,
            always: true,
            servings: null
          },
          // One without its amount doesn't stop a side being saved.
          {
            kind: 'ingredient',
            ingredientId: ING_BACON,
            always: true,
            amount: null
          }
        ]
      })
    })
    openStep('dish')
    const kind = (name: string) =>
      screen.getByRole('radio', {
        name: new RegExp(`^${name}`)
      }) as HTMLInputElement
    expect(kind(tk('recipes.form.kinds.main.label')).checked).toBe(true)
    fireEvent.click(kind(tk('recipes.form.kinds.side.label')))
    expect(
      screen.queryByRole('combobox', {
        name: tk('recipes.form.sides.always.label')
      })
    ).toBeNull()
    save()

    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.calls[0][0]).toMatchObject({
      isSide: true,
      favourite: false,
      sides: []
    })
  })

  it('offers to add an unknown side as a new ingredient', () => {
    renderForm()
    openStep('sides')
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
      unused: false,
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
      favourite: false,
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
      openStep('ingredients')
      const choices = () =>
        within(
          screen.getByRole('group', {
            name: new RegExp(`^${tk('recipes.form.mainProtein.label')}`)
          })
        ).getAllByRole('radio')
      expect(choices()).toHaveLength(2)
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
      openStep('planning')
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
      openStep('dish')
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

describe('RecipeForm reviewing an import (#249)', () => {
  const line = (
    text: string,
    extra: Partial<IngredientLineDraft> = {}
  ): IngredientLineDraft => ({
    text,
    heading: false,
    name: null,
    quantity: null,
    unit: null,
    approximate: false,
    measured: null,
    ingredientId: null,
    amount: null,
    flagged: true,
    ...extra
  })

  const draft = (extra: Partial<RecipeDraft> = {}): RecipeDraft => ({
    name: 'Baconpasta',
    servings: 4,
    pageServings: 4,
    cookingMinutes: 30,
    instructions: 'Stek baconet.',
    sourceUrl: 'https://example.com/pasta',
    lines: [
      line('Sås', {
        heading: true,
        flagged: false
      }),
      line('200 g bacon', {
        name: 'bacon',
        ingredientId: ING_BACON,
        measured: {
          amount: 200,
          unit: 'g'
        },
        amount: 200,
        flagged: false
      }),
      line('2 dl grädde', {
        name: 'grädde',
        ingredientId: ING_GRADDE,
        measured: {
          amount: 200,
          unit: 'ml'
        },
        amount: 200,
        flagged: false
      }),
      line('300 g sparris', {
        name: 'sparris',
        measured: {
          amount: 300,
          unit: 'g'
        }
      })
    ],
    ...extra
  })

  it('fills the form from the draft, with headings and original lines shown', () => {
    renderForm({
      draft: draft()
    })
    expect(control(tk('recipes.form.name.label')).value).toBe('Baconpasta')
    expect(control(tk('recipes.form.sourceUrl.label')).value).toBe(
      'https://example.com/pasta'
    )
    expect(screen.getByText('Sås')).toBeTruthy()
    expect(
      screen.getByText(
        tk('recipes.form.line.fromRecipe', {
          text: '2 dl grädde'
        })
      )
    ).toBeTruthy()
    expect(screen.getByText(tk('recipes.import.reviewNotice'))).toBeTruthy()
  })

  it('drops headings on save, and a heading can be removed', async () => {
    const { onSubmit } = renderForm({
      draft: draft({
        lines: draft().lines.slice(0, 3)
      })
    })
    save()
    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.calls[0][0].lines).toEqual([
      {
        ingredientId: ING_BACON,
        amount: 200
      },
      {
        ingredientId: ING_GRADDE,
        amount: 200
      }
    ])
    cleanup()
    renderForm({
      draft: draft()
    })
    openStep('ingredients')
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('recipes.form.line.removeHeading', {
          text: 'Sås'
        })
      })
    )
    expect(screen.queryByText('Sås')).toBeNull()
  })

  it('shows a flagged line with an empty amount, and offers a quick-add from its name', () => {
    renderForm({
      draft: draft()
    })
    openStep('ingredients')
    expect(screen.getByText(tk('recipes.form.line.flagged'))).toBeTruthy()
    expect(
      screen.getByRole('button', {
        name: tk('recipes.newIngredientOption.named', {
          name: 'sparris'
        })
      })
    ).toBeTruthy()
  })

  it('does not save while a flagged line has no amount', async () => {
    const { onSubmit } = renderForm({
      draft: draft()
    })
    save()
    await screen.findAllByText(tk('recipes.form.line.ingredientRequired'))
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('recalculates every amount when the servings change', () => {
    renderForm({
      draft: draft()
    })
    type(control(tk('recipes.form.servings.label')), '6')
    const amounts = screen
      .getAllByLabelText(new RegExp(`^${tk('recipes.form.line.amountLabel')}`))
      .map((input) => (input as HTMLInputElement).value)
    expect(amounts.slice(0, 2)).toEqual([
      '300',
      '300'
    ])
  })

  it('leaves servings empty when the page gave none, and scales from the page number', () => {
    renderForm({
      draft: draft({
        servings: null,
        pageServings: 24
      })
    })
    expect(control(tk('recipes.form.servings.label')).value).toBe('')
    type(control(tk('recipes.form.servings.label')), '6')
    const amounts = screen
      .getAllByLabelText(new RegExp(`^${tk('recipes.form.line.amountLabel')}`))
      .map((input) => (input as HTMLInputElement).value)
    // 200 g for 24 servings is 50 g for 6.
    expect(amounts[0]).toBe('50')
  })

  it('sums lines of the same ingredient on save', async () => {
    const { onSubmit } = renderForm({
      draft: draft({
        lines: [
          line('1 dl grädde', {
            ingredientId: ING_GRADDE,
            measured: {
              amount: 100,
              unit: 'ml'
            },
            amount: 100,
            flagged: false
          }),
          line('2 dl grädde', {
            ingredientId: ING_GRADDE,
            measured: {
              amount: 200,
              unit: 'ml'
            },
            amount: 200,
            flagged: false
          })
        ]
      })
    })
    expect(screen.getAllByText(tk('recipes.form.line.duplicate'))).toHaveLength(
      2
    )
    save()
    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.calls[0][0].lines).toEqual([
      {
        ingredientId: ING_GRADDE,
        amount: 300
      }
    ])
  })

  it('stops at 100 lines after summing', async () => {
    const many = Array.from(
      {
        length: 101
      },
      (_, i) => line(`rad ${i}`)
    )
    const { onSubmit } = renderForm({
      draft: draft({
        lines: many
      })
    })
    save()
    await screen.findByText(
      tk('recipes.form.lines.tooMany', {
        max: 100,
        count: 1
      })
    )
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('opens the manual form with the link kept after a failed import', () => {
    renderForm({
      draft: emptyDraft('https://www.coop.se/recept/x')
    })
    expect(control(tk('recipes.form.sourceUrl.label')).value).toBe(
      'https://www.coop.se/recept/x'
    )
    expect(screen.getByText(tk('recipes.import.manualNotice'))).toBeTruthy()
    openStep('ingredients')
    expect(
      screen.getByRole('button', {
        name: tk('recipes.paste.open')
      })
    ).toBeTruthy()
  })
})

describe('RecipeForm steps (#356)', () => {
  const isCurrent = (step: RecipeStep) =>
    stepButton(step).getAttribute('aria-current') === 'step'
  const heading = (step: RecipeStep) =>
    screen.queryByRole('heading', {
      name: tk(`recipes.form.steps.${step}.title`)
    })

  it('opens a new recipe on the first step and an existing one on the summary', () => {
    renderForm()
    expect(isCurrent('dish')).toBe(true)
    expect(heading('dish')).toBeTruthy()
    expect(heading('review')).toBeNull()
    cleanup()
    renderForm({
      recipe: recipe('rec', 'Gräddsås')
    })
    expect(isCurrent('review')).toBe(true)
    expect(screen.getByText('Gräddsås')).toBeTruthy()
    expect(screen.getByText(`Grädde 100 ${unitShort('ml')}`)).toBeTruthy()
  })

  it('opens any step from the bar with nothing filled in, unmarked', () => {
    renderForm()
    for (const step of [
      'review',
      'sides',
      'planning',
      'ingredients',
      'dish'
    ] as const) {
      openStep(step)
      expect(heading(step)).toBeTruthy()
      expect(isIncomplete(step)).toBe(false)
    }
  })

  it('goes on with Nästa, and back to a step from the summary', () => {
    renderForm()
    const next = () =>
      screen.queryByRole('button', {
        name: tk('common.next')
      })
    for (const step of [
      'ingredients',
      'sides',
      'planning',
      'review'
    ] as const) {
      fireEvent.click(next() as HTMLElement)
      expect(isCurrent(step)).toBe(true)
      expect(document.activeElement).toBe(heading(step))
    }
    expect(next()).toBeNull()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('recipes.form.summary.changeStep', {
          step: tk('recipes.form.steps.planning.name')
        })
      })
    )
    expect(isCurrent('planning')).toBe(true)
  })

  it('marks every step that misses something, and leads to it', async () => {
    const { onSubmit } = renderForm()
    // An error from typing doesn't hide what else is missing.
    type(control(tk('recipes.form.servings.label')), '0')
    openStep('review')
    save()
    await waitFor(() => expect(isIncomplete('dish')).toBe(true))
    expect(isIncomplete('ingredients')).toBe(true)
    expect(isIncomplete('sides')).toBe(false)
    expect(isIncomplete('planning')).toBe(false)
    expect(isIncomplete('review')).toBe(false)
    expect(isCurrent('review')).toBe(true)
    expect(onSubmit).not.toHaveBeenCalled()

    // What is missing is only read out; the steps and the summary show it.
    const alert = screen.getByRole('alert')
    expect(alert.className).toBe('sr-only')
    for (const field of [
      'name',
      'servings',
      'cookingMinutes'
    ] as const) {
      expect(alert.textContent).toContain(tk(`recipes.form.${field}.label`))
    }
    // The summary leads to the first field that needs fixing.
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('recipes.form.summary.changeStep', {
          step: tk('recipes.form.steps.dish.name')
        })
      })
    )
    expect(isCurrent('dish')).toBe(true)
    expect(document.activeElement).toBe(control(tk('recipes.form.name.label')))

    type(control(tk('recipes.form.name.label')), 'Gryta')
    type(control(tk('recipes.form.servings.label')), '4')
    type(control(tk('recipes.form.cookingMinutes.label')), '30')
    await waitFor(() => expect(isIncomplete('dish')).toBe(false))
    expect(isIncomplete('ingredients')).toBe(true)
  })

  it('can be saved again once what was missing is filled in', async () => {
    const { onSubmit } = renderForm({
      recipe: recipe('rec', 'Gräddsås')
    })
    type(control(tk('recipes.form.cookingMinutes.label')), '')
    save()
    await waitFor(() => expect(isIncomplete('dish')).toBe(true))
    type(control(tk('recipes.form.cookingMinutes.label')), '15')
    await waitFor(() => expect(isIncomplete('dish')).toBe(false))
    expect(screen.queryByRole('alert')).toBeNull()
    save()
    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
  })

  it('has no step for sides on a side, also after a save that missed an amount', async () => {
    const { onSubmit } = renderForm({
      recipe: recipe('rec', 'Gräddsås')
    })
    openStep('sides')
    pickSide('always', 'tortilla')
    save()
    await waitFor(() => expect(isIncomplete('sides')).toBe(true))
    openStep('dish')
    fireEvent.click(
      screen.getByRole('radio', {
        name: new RegExp(`^${tk('recipes.form.kinds.side.label')}`)
      })
    )
    expect(
      screen.queryByRole('button', {
        name: new RegExp(`^${tk('recipes.form.steps.sides.name')}`)
      })
    ).toBeNull()
    save()
    await waitFor(() => expect(onSubmit).toHaveBeenCalled())
    expect(onSubmit.mock.calls[0][0].sides).toEqual([])
  })

  it('answers the yes/no questions with Nej until changed', () => {
    renderForm()
    openStep('planning')
    for (const question of [
      tk('recipes.form.favourite.label'),
      tk('recipes.form.leftoverFriendly.label'),
      tk('recipes.form.freezable.label')
    ]) {
      expect(answer(question, false).checked).toBe(true)
      fireEvent.click(answer(question, true))
      expect(answer(question, true).checked).toBe(true)
      expect(answer(question, false).checked).toBe(false)
    }
  })

  it('shows why the last save failed on every step, keeping what was typed', () => {
    renderForm({
      saveError: 'Ingen uppkoppling'
    })
    type(control(tk('recipes.form.name.label')), 'Gryta')
    for (const step of [
      'ingredients',
      'review',
      'dish'
    ] as const) {
      openStep(step)
      expect(screen.getByRole('alert').textContent).toBe('Ingen uppkoppling')
    }
    expect(control(tk('recipes.form.name.label')).value).toBe('Gryta')
  })
})
