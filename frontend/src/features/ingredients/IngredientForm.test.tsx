// @vitest-environment jsdom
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
  CAT_CHARK,
  CAT_MEJERI,
  CAT_NEW,
  FAM_FLASK,
  FAM_NEW,
  FAM_NOT,
  ING_BACON,
  ING_GRADDE
} from '@/api/mock-ids'
import { tk } from '@/test/tk'
import type {
  BaseUnit,
  Ingredient,
  IngredientInput,
  ProteinFamily,
  ProteinFamilyInput,
  StoreCategory
} from './api'
import { IngredientForm, type IngredientFormProps } from './IngredientForm'
import { frozenLockedMessage, unitLockedMessage } from './labels'

const categories: StoreCategory[] = [
  {
    id: CAT_CHARK,
    name: 'Chark'
  },
  {
    id: CAT_MEJERI,
    name: 'Mejeri'
  }
]

const families: ProteinFamily[] = [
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

const bacon: Ingredient = {
  unused: null,
  id: ING_BACON,
  name: 'Bacon',
  storeCategoryId: CAT_CHARK,
  baseUnit: 'g',
  fresh: false,
  canBeFrozen: true,
  freezerMode: 'wholePack',
  thawDaysAhead: 1,
  isProtein: true,
  proteinFamilyId: FAM_FLASK
}

const gradde: Ingredient = {
  unused: null,
  id: ING_GRADDE,
  name: 'Grädde',
  storeCategoryId: CAT_MEJERI,
  baseUnit: 'ml',
  fresh: true,
  canBeFrozen: false,
  freezerMode: null,
  thawDaysAhead: null,
  isProtein: false,
  proteinFamilyId: null
}

function renderForm(props: Partial<IngredientFormProps> = {}) {
  const onSubmit = vi
    .fn<(input: IngredientInput) => Promise<void>>()
    .mockResolvedValue()
  const onCreateCategory = vi
    .fn<(name: string) => Promise<StoreCategory>>()
    .mockImplementation(async (name) => ({
      id: CAT_NEW,
      name
    }))
  const onSaveFamily = vi
    .fn<(input: ProteinFamilyInput, id?: string) => Promise<ProteinFamily>>()
    .mockImplementation(async (input, id) => ({
      id: id ?? FAM_NEW,
      ...input
    }))
  render(
    <IngredientForm
      categories={categories}
      existingNames={[
        'Bacon',
        'Grädde'
      ]}
      onSubmit={onSubmit}
      onCancel={() => {}}
      onCreateCategory={onCreateCategory}
      families={families}
      onSaveFamily={onSaveFamily}
      {...props}
    />
  )
  return {
    onSubmit,
    onCreateCategory,
    onSaveFamily
  }
}

const F = {
  name: tk('ingredients.form.name.label'),
  category: tk('ingredients.form.category.label'),
  newCategory: tk('ingredients.form.category.new'),
  shelfLife: tk('ingredients.form.shelfLife.label'),
  freezerMode: tk('ingredients.form.freezerMode.label'),
  thawDays: tk('ingredients.form.thawDays.label'),
  protein: tk('ingredients.form.protein.label'),
  family: tk('ingredients.family.label'),
  newFamily: tk('ingredients.family.new'),
  addFamily: tk('ingredients.family.add'),
  familyName: tk('ingredients.family.nameLabel'),
  customEmoji: tk('ingredients.family.customEmojiLabel')
}

/** A shelf-life option's radio button. */
function shelfLife(option: 'neither' | 'fresh' | 'frozen') {
  return within(
    screen.getByRole('group', {
      name: new RegExp(`^${F.shelfLife}`)
    })
  ).getByLabelText<HTMLInputElement>(
    new RegExp(tk(`ingredients.form.shelfLife.options.${option}.label`))
  )
}

/** A base unit's radio label: its name with the short form in brackets. */
function unitOption(unit: BaseUnit) {
  return `${tk(`ingredients.units.${unit}.label`)} (${tk(`ingredients.units.${unit}.short`)})`
}

/** The control labelled exactly `label`, with or without the required `*`. */
function control<T extends HTMLElement = HTMLInputElement>(label: string) {
  return screen.getByLabelText(new RegExp(`^${label}[*]?$`)) as T
}

function type(label: string, value: string) {
  fireEvent.change(control(label), {
    target: {
      value
    }
  })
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

describe('IngredientForm', () => {
  it('requires a name and a category', async () => {
    const { onSubmit } = renderForm()

    save()

    expect(
      await screen.findByText(tk('ingredients.form.name.required'))
    ).toBeTruthy()
    expect(
      screen.getByText(tk('ingredients.form.category.required'))
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('rejects a name the household already has', async () => {
    const { onSubmit } = renderForm()

    type(F.name, ' grädde ')
    save()

    expect(
      await screen.findByText(
        tk('ingredients.errors.duplicateIngredient', {
          name: 'grädde'
        })
      )
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('shows freezer fields only when it can be frozen, and saves them', async () => {
    const { onSubmit } = renderForm()

    expect(screen.queryByText(F.freezerMode)).toBeNull()
    type(F.name, 'Tortillabröd')
    fireEvent.change(control<HTMLSelectElement>(F.category), {
      target: {
        value: CAT_MEJERI
      }
    })
    fireEvent.click(screen.getByLabelText(unitOption('pieces')))
    fireEvent.click(shelfLife('frozen'))
    fireEvent.click(
      screen.getByLabelText(
        new RegExp(tk('ingredients.freezerModes.loose.label'))
      )
    )
    type(F.thawDays, '2')
    save()

    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        name: 'Tortillabröd',
        storeCategoryId: CAT_MEJERI,
        baseUnit: 'pieces',
        fresh: false,
        canBeFrozen: true,
        freezerMode: 'loose',
        thawDaysAhead: 2,
        isProtein: false,
        proteinFamilyId: null
      })
    )
  })

  it('saves perishable, freezable or neither, never both', async () => {
    const { onSubmit } = renderForm({
      ingredient: gradde
    })

    expect(shelfLife('fresh').checked).toBe(true)
    fireEvent.click(shelfLife('frozen'))
    save()
    await waitFor(() =>
      expect(onSubmit).toHaveBeenLastCalledWith(
        expect.objectContaining({
          fresh: false,
          canBeFrozen: true
        })
      )
    )
    fireEvent.click(shelfLife('fresh'))
    save()
    await waitFor(() =>
      expect(onSubmit).toHaveBeenLastCalledWith(
        expect.objectContaining({
          fresh: true,
          canBeFrozen: false
        })
      )
    )
    fireEvent.click(shelfLife('neither'))
    save()
    await waitFor(() =>
      expect(onSubmit).toHaveBeenLastCalledWith(
        expect.objectContaining({
          fresh: false,
          canBeFrozen: false
        })
      )
    )
  })

  it('opens an ingredient that still has both flags as freezable', async () => {
    const { onSubmit } = renderForm({
      ingredient: {
        ...bacon,
        fresh: true
      }
    })

    expect(shelfLife('frozen').checked).toBe(true)
    expect(screen.getByText(F.freezerMode)).toBeTruthy()
    save()
    const { id: _id, unused: _unused, ...rest } = bacon
    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith(rest))
  })

  it('clears the freezer details when no longer freezable', async () => {
    const { onSubmit } = renderForm({
      ingredient: bacon
    })

    expect(control(F.thawDays).value).toBe('1')
    fireEvent.click(shelfLife('fresh'))
    expect(screen.queryByText(F.freezerMode)).toBeNull()
    save()

    const { id: _id, unused: _unused, ...rest } = bacon
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        ...rest,
        fresh: true,
        canBeFrozen: false,
        freezerMode: null,
        thawDaysAhead: null
      })
    )
  })

  it('keeps the unit and freezing that recipes and packs rely on', async () => {
    const { onSubmit } = renderForm({
      ingredient: bacon,
      usage: {
        recipes: 2,
        packs: 1
      }
    })

    fireEvent.click(screen.getByLabelText(unitOption('ml')))
    expect(
      await screen.findByText(
        unitLockedMessage(bacon, {
          recipes: 2,
          packs: 1
        }) as string
      )
    ).toBeTruthy()
    fireEvent.click(shelfLife('fresh'))
    expect(
      await screen.findByText(frozenLockedMessage(bacon, 1) as string)
    ).toBeTruthy()
    save()
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(onSubmit).not.toHaveBeenCalled()

    fireEvent.click(screen.getByLabelText(unitOption('g')))
    fireEvent.click(shelfLife('frozen'))
    save()
    await waitFor(() => expect(onSubmit).toHaveBeenCalledOnce())
  })

  it('lets the unit and freezing change when nothing uses them', async () => {
    const { onSubmit } = renderForm({
      ingredient: bacon,
      usage: {
        recipes: 0,
        packs: 0
      }
    })

    fireEvent.click(screen.getByLabelText(unitOption('ml')))
    fireEvent.click(shelfLife('neither'))
    save()
    await waitFor(() => expect(onSubmit).toHaveBeenCalledOnce())
  })

  it('lets an ingredient keep its own name when edited', async () => {
    const { onSubmit } = renderForm({
      ingredient: bacon
    })

    save()

    await waitFor(() => expect(onSubmit).toHaveBeenCalledOnce())
  })

  it('rejects thaw days outside 1–7', async () => {
    const { onSubmit } = renderForm({
      ingredient: bacon
    })

    type(F.thawDays, '8')
    save()

    expect(
      await screen.findByText(
        tk('ingredients.form.thawDays.invalid', {
          max: 7
        })
      )
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('defaults a newly freezable ingredient to thawing 1 day ahead', async () => {
    const { onSubmit } = renderForm()

    type(F.name, 'Kycklingfilé')
    fireEvent.change(control<HTMLSelectElement>(F.category), {
      target: {
        value: CAT_CHARK
      }
    })
    fireEvent.click(shelfLife('frozen'))
    save()

    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith(
        expect.objectContaining({
          freezerMode: 'wholePack',
          thawDaysAhead: 1
        })
      )
    )
  })

  it('saves same-day thawing as 0 and no thawing as null', async () => {
    const { onSubmit } = renderForm({
      ingredient: bacon
    })

    fireEvent.click(
      screen.getByLabelText(
        new RegExp(tk('ingredients.form.thawMode.options.sameDay.label'))
      )
    )
    expect(screen.queryByLabelText(new RegExp(`^${F.thawDays}`))).toBeNull()
    save()
    await waitFor(() =>
      expect(onSubmit).toHaveBeenLastCalledWith(
        expect.objectContaining({
          thawDaysAhead: 0
        })
      )
    )

    fireEvent.click(
      screen.getByLabelText(
        new RegExp(tk('ingredients.form.thawMode.options.none.label'))
      )
    )
    save()
    await waitFor(() =>
      expect(onSubmit).toHaveBeenLastCalledWith(
        expect.objectContaining({
          thawDaysAhead: null
        })
      )
    )
  })

  it('opens an ingredient thawed the same day on that choice', () => {
    renderForm({
      ingredient: {
        ...bacon,
        thawDaysAhead: 0
      }
    })

    expect(
      (
        screen.getByLabelText(
          new RegExp(tk('ingredients.form.thawMode.options.sameDay.label'))
        ) as HTMLInputElement
      ).checked
    ).toBe(true)
  })

  it('adds a new store category and selects it', async () => {
    const { onCreateCategory } = renderForm()

    fireEvent.click(
      screen.getByRole('button', {
        name: F.newCategory
      })
    )
    const input = control(F.newCategory)
    fireEvent.change(input, {
      target: {
        value: 'Frukt och grönt'
      }
    })
    fireEvent.keyDown(input, {
      key: 'Enter'
    })

    await waitFor(() =>
      expect(onCreateCategory).toHaveBeenCalledWith('Frukt och grönt')
    )
    await waitFor(() =>
      expect(screen.queryByLabelText(F.newCategory)).toBeNull()
    )
    expect(control<HTMLSelectElement>(F.category).value).toBe(CAT_NEW)
  })

  it('says the category exists when the API answers 409', async () => {
    renderForm({
      onCreateCategory: vi.fn().mockRejectedValue({
        status: 409,
        title: 'Conflict',
        detail: 'A store category named Frukt och grönt already exists'
      })
    })

    fireEvent.click(
      screen.getByRole('button', {
        name: F.newCategory
      })
    )
    const input = control(F.newCategory)
    fireEvent.change(input, {
      target: {
        value: 'Frukt och grönt'
      }
    })
    fireEvent.keyDown(input, {
      key: 'Enter'
    })

    expect(
      await screen.findByText(
        tk('ingredients.errors.duplicateCategory', {
          name: 'Frukt och grönt'
        })
      )
    ).toBeTruthy()
  })

  it('shows why the last save failed', () => {
    renderForm({
      saveError: tk('ingredients.errors.saveFailed')
    })

    expect(screen.getByRole('alert').textContent).toBe(
      tk('ingredients.errors.saveFailed')
    )
  })

  it('picks an existing category instead of adding a duplicate', async () => {
    const { onCreateCategory } = renderForm()

    fireEvent.click(
      screen.getByRole('button', {
        name: F.newCategory
      })
    )
    type(F.newCategory, 'mejeri')
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.add')
      })
    )

    await waitFor(() =>
      expect(control<HTMLSelectElement>(F.category).value).toBe(CAT_MEJERI)
    )
    expect(onCreateCategory).not.toHaveBeenCalled()
  })

  it('requires a family for a protein', async () => {
    const { onSubmit } = renderForm({
      ingredient: gradde
    })

    expect(screen.queryByText(F.family)).toBeNull()
    fireEvent.click(screen.getByLabelText(F.protein))
    save()

    expect(
      await screen.findByText(tk('ingredients.form.protein.familyRequired'))
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()

    fireEvent.change(control<HTMLSelectElement>(F.family), {
      target: {
        value: FAM_NOT
      }
    })
    save()

    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith(
        expect.objectContaining({
          isProtein: true,
          proteinFamilyId: FAM_NOT
        })
      )
    )
  })

  it('clears the family when no longer a protein', async () => {
    const { onSubmit } = renderForm({
      ingredient: bacon
    })

    expect(control<HTMLSelectElement>(F.family).value).toBe(FAM_FLASK)
    fireEvent.click(screen.getByLabelText(F.protein))
    save()

    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith(
        expect.objectContaining({
          isProtein: false,
          proteinFamilyId: null
        })
      )
    )
  })

  it('adds a family with an emoji typed in, and selects it', async () => {
    const { onSaveFamily } = renderForm({
      ingredient: gradde
    })

    fireEvent.click(screen.getByLabelText(F.protein))
    fireEvent.click(
      screen.getByRole('button', {
        name: F.newFamily
      })
    )
    const addButton = screen.getByRole('button', {
      name: F.addFamily
    })
    fireEvent.click(addButton)
    expect(
      await screen.findByText(tk('ingredients.family.nameRequired'))
    ).toBeTruthy()
    expect(
      screen.getByText(tk('ingredients.family.emojiRequired'))
    ).toBeTruthy()

    type(F.familyName, 'Kalv')
    // Typing a second emoji replaces the first.
    type(F.customEmoji, '🐮🐄')
    expect(control(F.customEmoji).value).toBe('🐄')
    fireEvent.click(addButton)

    await waitFor(() =>
      expect(onSaveFamily).toHaveBeenCalledWith(
        {
          name: 'Kalv',
          emoji: '🐄'
        },
        undefined
      )
    )
    await waitFor(() =>
      expect(control<HTMLSelectElement>(F.family).value).toBe(FAM_NEW)
    )
  })

  it('says the family exists when the API answers 409', async () => {
    renderForm({
      ingredient: gradde,
      onSaveFamily: vi.fn().mockRejectedValue({
        status: 409,
        title: 'Conflict',
        detail: 'A protein family named Kalv already exists'
      })
    })

    fireEvent.click(screen.getByLabelText(F.protein))
    fireEvent.click(
      screen.getByRole('button', {
        name: F.newFamily
      })
    )
    type(F.familyName, 'Kalv')
    type(F.customEmoji, '🐄')
    fireEvent.click(
      screen.getByRole('button', {
        name: F.addFamily
      })
    )

    expect(
      await screen.findByText(
        tk('ingredients.errors.duplicateFamilyNew', {
          name: 'Kalv'
        })
      )
    ).toBeTruthy()
  })

  it('asks to try again when saving a family fails otherwise', async () => {
    renderForm({
      ingredient: gradde,
      onSaveFamily: vi.fn().mockRejectedValue({
        status: 500,
        title: 'Internal Server Error'
      })
    })

    fireEvent.click(screen.getByLabelText(F.protein))
    fireEvent.click(
      screen.getByRole('button', {
        name: F.newFamily
      })
    )
    type(F.familyName, 'Kalv')
    type(F.customEmoji, '🐄')
    fireEvent.click(
      screen.getByRole('button', {
        name: F.addFamily
      })
    )

    expect(
      await screen.findByText(tk('ingredients.family.addFailed'))
    ).toBeTruthy()
  })

  it('rejects text that is not an emoji', async () => {
    const { onSaveFamily } = renderForm({
      ingredient: gradde
    })

    fireEvent.click(screen.getByLabelText(F.protein))
    fireEvent.click(
      screen.getByRole('button', {
        name: F.newFamily
      })
    )
    type(F.familyName, 'Kalv')
    type(F.customEmoji, 'k')
    fireEvent.click(
      screen.getByRole('button', {
        name: F.addFamily
      })
    )

    expect(
      await screen.findByText(tk('ingredients.family.emojiRequired'))
    ).toBeTruthy()
    expect(onSaveFamily).not.toHaveBeenCalled()
  })

  it('edits the picked family', async () => {
    const { onSaveFamily } = renderForm({
      ingredient: bacon
    })

    fireEvent.click(
      screen.getByRole('button', {
        name: tk('ingredients.family.edit', {
          name: 'Fläsk'
        })
      })
    )
    expect(control(F.familyName).value).toBe('Fläsk')
    expect(
      screen
        .getByRole('button', {
          name: tk('ingredients.family.emojis.pig')
        })
        .getAttribute('aria-pressed')
    ).toBe('true')
    type(F.familyName, 'Gris')
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('ingredients.family.emojis.game')
      })
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('ingredients.family.save')
      })
    )

    await waitFor(() =>
      expect(onSaveFamily).toHaveBeenCalledWith(
        {
          name: 'Gris',
          emoji: '🦌'
        },
        FAM_FLASK
      )
    )
    expect(
      await screen.findByRole('option', {
        name: '🦌 Gris'
      })
    ).toBeTruthy()
  })

  it('picks an existing family instead of adding a duplicate', async () => {
    const { onSaveFamily } = renderForm({
      ingredient: gradde
    })

    fireEvent.click(screen.getByLabelText(F.protein))
    fireEvent.click(
      screen.getByRole('button', {
        name: F.newFamily
      })
    )
    type(F.familyName, 'nöt')
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('ingredients.family.emojis.cow')
      })
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: F.addFamily
      })
    )

    await waitFor(() =>
      expect(control<HTMLSelectElement>(F.family).value).toBe(FAM_NOT)
    )
    expect(onSaveFamily).not.toHaveBeenCalled()
  })
})
