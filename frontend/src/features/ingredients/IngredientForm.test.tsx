// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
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
import type {
  Ingredient,
  IngredientInput,
  ProteinFamily,
  ProteinFamilyInput,
  StoreCategory
} from './api'
import { IngredientForm, type IngredientFormProps } from './IngredientForm'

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
  id: ING_BACON,
  name: 'Bacon',
  storeCategoryId: CAT_CHARK,
  baseUnit: 'g',
  fresh: true,
  canBeFrozen: true,
  freezerMode: 'wholePack',
  thawDaysAhead: 1,
  isProtein: true,
  proteinFamilyId: FAM_FLASK
}

const gradde: Ingredient = {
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
      name: 'Spara'
    })
  )

afterEach(() => {
  cleanup()
})

describe('IngredientForm', () => {
  it('requires a name and a category', async () => {
    const { onSubmit } = renderForm()

    save()

    expect(await screen.findByText('Fyll i ett namn.')).toBeTruthy()
    expect(screen.getByText('Välj en kategori.')).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('rejects a name the household already has', async () => {
    const { onSubmit } = renderForm()

    type('Namn', ' grädde ')
    save()

    expect(
      await screen.findByText(
        'Det finns redan en ingrediens som heter grädde. Välj ett annat namn.'
      )
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('shows freezer fields only when it can be frozen, and saves them', async () => {
    const { onSubmit } = renderForm()

    expect(screen.queryByText('Frysläge')).toBeNull()
    type('Namn', 'Tortillabröd')
    fireEvent.change(control<HTMLSelectElement>('Butikskategori'), {
      target: {
        value: CAT_MEJERI
      }
    })
    fireEvent.click(screen.getByLabelText('Styck (st)'))
    fireEvent.click(screen.getByLabelText('Kan frysas'))
    fireEvent.click(screen.getByLabelText(/Lösvikt/))
    type('Antal dagar innan', '2')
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

  it('clears the freezer details when unticked', async () => {
    const { onSubmit } = renderForm({
      ingredient: bacon
    })

    expect(control('Antal dagar innan').value).toBe('1')
    fireEvent.click(screen.getByLabelText('Kan frysas'))
    expect(screen.queryByText('Frysläge')).toBeNull()
    save()

    const { id: _id, ...rest } = bacon
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        ...rest,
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

    fireEvent.click(screen.getByLabelText('Milliliter (ml)'))
    expect(
      await screen.findByText(
        'Grundenheten kan inte ändras medan 2 recept och 1 förpackning i frysen använder Bacon. Behåll gram, eller ta bort Bacon ur dem först.'
      )
    ).toBeTruthy()
    fireEvent.click(screen.getByLabelText('Kan frysas'))
    expect(
      await screen.findByText(
        'Det ligger 1 förpackning Bacon i frysen. Ta ut den ur frysen innan du bockar ur Kan frysas.'
      )
    ).toBeTruthy()
    save()
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(onSubmit).not.toHaveBeenCalled()

    fireEvent.click(screen.getByLabelText('Gram (g)'))
    fireEvent.click(screen.getByLabelText('Kan frysas'))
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

    fireEvent.click(screen.getByLabelText('Milliliter (ml)'))
    fireEvent.click(screen.getByLabelText('Kan frysas'))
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

    type('Antal dagar innan', '8')
    save()

    expect(
      await screen.findByText('Ange ett heltal mellan 1 och 7.')
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('defaults a newly freezable ingredient to thawing 1 day ahead', async () => {
    const { onSubmit } = renderForm()

    type('Namn', 'Kycklingfilé')
    fireEvent.change(control<HTMLSelectElement>('Butikskategori'), {
      target: {
        value: CAT_CHARK
      }
    })
    fireEvent.click(screen.getByLabelText('Kan frysas'))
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

    fireEvent.click(screen.getByLabelText(/Samma dag/))
    expect(screen.queryByLabelText(/^Antal dagar innan/)).toBeNull()
    save()
    await waitFor(() =>
      expect(onSubmit).toHaveBeenLastCalledWith(
        expect.objectContaining({
          thawDaysAhead: 0
        })
      )
    )

    fireEvent.click(screen.getByLabelText(/Behöver inte tinas/))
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
      (screen.getByLabelText(/Samma dag/) as HTMLInputElement).checked
    ).toBe(true)
  })

  it('adds a new store category and selects it', async () => {
    const { onCreateCategory } = renderForm()

    fireEvent.click(
      screen.getByRole('button', {
        name: 'Ny kategori'
      })
    )
    const input = control('Ny kategori')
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
      expect(screen.queryByLabelText('Ny kategori')).toBeNull()
    )
    expect(control<HTMLSelectElement>('Butikskategori').value).toBe(CAT_NEW)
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
        name: 'Ny kategori'
      })
    )
    const input = control('Ny kategori')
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
        'Det finns redan en kategori som heter Frukt och grönt. Välj den i listan.'
      )
    ).toBeTruthy()
  })

  it('shows why the last save failed', () => {
    renderForm({
      saveError: 'Det gick inte att spara. Försök igen.'
    })

    expect(screen.getByRole('alert').textContent).toBe(
      'Det gick inte att spara. Försök igen.'
    )
  })

  it('picks an existing category instead of adding a duplicate', async () => {
    const { onCreateCategory } = renderForm()

    fireEvent.click(
      screen.getByRole('button', {
        name: 'Ny kategori'
      })
    )
    type('Ny kategori', 'mejeri')
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Lägg till'
      })
    )

    await waitFor(() =>
      expect(control<HTMLSelectElement>('Butikskategori').value).toBe(
        CAT_MEJERI
      )
    )
    expect(onCreateCategory).not.toHaveBeenCalled()
  })

  it('requires a family for a protein', async () => {
    const { onSubmit } = renderForm({
      ingredient: gradde
    })

    expect(screen.queryByText('Proteinfamilj')).toBeNull()
    fireEvent.click(screen.getByLabelText('Protein'))
    save()

    expect(
      await screen.findByText('Välj en familj, eller lägg till en ny.')
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()

    fireEvent.change(control<HTMLSelectElement>('Proteinfamilj'), {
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

    expect(control<HTMLSelectElement>('Proteinfamilj').value).toBe(FAM_FLASK)
    fireEvent.click(screen.getByLabelText('Protein'))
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

    fireEvent.click(screen.getByLabelText('Protein'))
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Ny familj'
      })
    )
    const addButton = screen.getByRole('button', {
      name: 'Lägg till familj'
    })
    fireEvent.click(addButton)
    expect(await screen.findByText('Fyll i ett namn på familjen.')).toBeTruthy()
    expect(
      screen.getByText('Välj en emoji, eller skriv in en egen.')
    ).toBeTruthy()

    type('Namn på familjen', 'Kalv')
    // Typing a second emoji replaces the first.
    type('Egen emoji', '🐮🐄')
    expect(control('Egen emoji').value).toBe('🐄')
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
      expect(control<HTMLSelectElement>('Proteinfamilj').value).toBe(FAM_NEW)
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

    fireEvent.click(screen.getByLabelText('Protein'))
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Ny familj'
      })
    )
    type('Namn på familjen', 'Kalv')
    type('Egen emoji', '🐄')
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Lägg till familj'
      })
    )

    expect(
      await screen.findByText(
        'Det finns redan en familj som heter Kalv. Välj den i listan.'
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

    fireEvent.click(screen.getByLabelText('Protein'))
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Ny familj'
      })
    )
    type('Namn på familjen', 'Kalv')
    type('Egen emoji', '🐄')
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Lägg till familj'
      })
    )

    expect(
      await screen.findByText(
        'Det gick inte att lägga till familjen. Försök igen.'
      )
    ).toBeTruthy()
  })

  it('rejects text that is not an emoji', async () => {
    const { onSaveFamily } = renderForm({
      ingredient: gradde
    })

    fireEvent.click(screen.getByLabelText('Protein'))
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Ny familj'
      })
    )
    type('Namn på familjen', 'Kalv')
    type('Egen emoji', 'k')
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Lägg till familj'
      })
    )

    expect(
      await screen.findByText('Välj en emoji, eller skriv in en egen.')
    ).toBeTruthy()
    expect(onSaveFamily).not.toHaveBeenCalled()
  })

  it('edits the picked family', async () => {
    const { onSaveFamily } = renderForm({
      ingredient: bacon
    })

    fireEvent.click(
      screen.getByRole('button', {
        name: 'Redigera Fläsk'
      })
    )
    expect(control('Namn på familjen').value).toBe('Fläsk')
    expect(
      screen
        .getByRole('button', {
          name: 'Gris'
        })
        .getAttribute('aria-pressed')
    ).toBe('true')
    type('Namn på familjen', 'Gris')
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Vilt'
      })
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Spara familj'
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

    fireEvent.click(screen.getByLabelText('Protein'))
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Ny familj'
      })
    )
    type('Namn på familjen', 'nöt')
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Ko'
      })
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Lägg till familj'
      })
    )

    await waitFor(() =>
      expect(control<HTMLSelectElement>('Proteinfamilj').value).toBe(FAM_NOT)
    )
    expect(onSaveFamily).not.toHaveBeenCalled()
  })
})
