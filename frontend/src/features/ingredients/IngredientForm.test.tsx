// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Ingredient, IngredientInput, StoreCategory } from './api'
import { IngredientForm, type IngredientFormProps } from './IngredientForm'

const categories: StoreCategory[] = [
  {
    id: 'cat-chark',
    name: 'Chark'
  },
  {
    id: 'cat-mejeri',
    name: 'Mejeri'
  }
]

const bacon: Ingredient = {
  id: 'ing-bacon',
  name: 'Bacon',
  storeCategoryId: 'cat-chark',
  baseUnit: 'g',
  fresh: true,
  canBeFrozen: true,
  freezerMode: 'wholePack',
  thawDaysAhead: 1
}

function renderForm(props: Partial<IngredientFormProps> = {}) {
  const onSubmit = vi
    .fn<(input: IngredientInput) => Promise<void>>()
    .mockResolvedValue()
  const onCreateCategory = vi
    .fn<(name: string) => Promise<StoreCategory>>()
    .mockImplementation(async (name) => ({
      id: 'cat-new',
      name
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
      {...props}
    />
  )
  return {
    onSubmit,
    onCreateCategory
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
        value: 'cat-mejeri'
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
        storeCategoryId: 'cat-mejeri',
        baseUnit: 'pieces',
        fresh: false,
        canBeFrozen: true,
        freezerMode: 'loose',
        thawDaysAhead: 2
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
        value: 'cat-chark'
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
    expect(control<HTMLSelectElement>('Butikskategori').value).toBe('cat-new')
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
        'cat-mejeri'
      )
    )
    expect(onCreateCategory).not.toHaveBeenCalled()
  })
})
