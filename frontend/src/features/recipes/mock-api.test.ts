import { describe, expect, it } from 'vitest'
import { ING_BROCCOLI, REC_ROSTAD_BROCCOLI, REC_WRAPS } from '@/api/mock-ids'
import type { PreferredSide, RecipeInput } from './api'
import { createRecipeMockHandler, seedRecipes } from './mock-api'

const url = (path = '') => `https://api.test/api/v1/recipes${path}`

function input(name: string, extra: Partial<RecipeInput> = {}): RecipeInput {
  const wraps = seedRecipes().find((r) => r.id === REC_WRAPS)
  if (!wraps) throw new Error('no seed wraps')
  const { id: _id, ...body } = wraps
  return {
    ...body,
    name,
    ...extra
  } as RecipeInput
}

/** Sends the request to the mock, which must answer it. */
async function send(
  handle: ReturnType<typeof createRecipeMockHandler>,
  request: Request
): Promise<Response> {
  const response = await handle(request)
  if (!response) throw new Error(`not answered: ${request.url}`)
  return response
}

const post = (body: RecipeInput) =>
  new Request(url(), {
    method: 'POST',
    body: JSON.stringify(body)
  })

const many = <T>(length: number, item: (i: number) => T) =>
  Array.from(
    {
      length
    },
    (_, i) => item(i)
  )

describe('the recipe mock', () => {
  it('gives new recipes UUIDs and refuses a duplicate name with 409 (#140)', async () => {
    const handle = createRecipeMockHandler()
    const created = await send(handle, post(input('Tacos')))
    expect(created.status).toBe(201)
    expect((await created.json()).id).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/
    )
    const duplicate = await send(handle, post(input('tacos')))
    expect(duplicate.status).toBe(409)
    expect((await duplicate.json()).code).toBe('duplicateName')
  })

  it('refuses more than 20 tags or 50 sides (#140)', async () => {
    const handle = createRecipeMockHandler()
    const tags = await send(
      handle,
      post(
        input('Tacos', {
          specialTags: many(21, (i) => `Tagg ${i}`)
        })
      )
    )
    expect(tags.status).toBe(422)
    const sides = await send(
      handle,
      post(
        input('Tacos', {
          sides: many(51, (i) => ({
            kind: 'ingredient' as const,
            ingredientId: `ingredient-${i}`,
            always: false,
            amount: 100
          }))
        })
      )
    )
    expect(sides.status).toBe(422)
  })

  it('saves favourite, false or as saved when the body leaves it out (#328)', async () => {
    const handle = createRecipeMockHandler()
    const { favourite: _left, ...without } = input('Tacos')
    const created = await (await send(handle, post(without))).json()
    expect(created.favourite).toBe(false)
    const update = async (body: object) =>
      (
        await send(
          handle,
          new Request(url(`/${created.id}`), {
            method: 'PUT',
            body: JSON.stringify(body)
          })
        )
      ).json()
    const hearted = await update({
      ...without,
      favourite: true
    })
    expect(hearted.favourite).toBe(true)
    // An app from before the field doesn't take the heart away.
    expect((await update(without)).favourite).toBe(true)
  })

  it('shows a side stored without an amount, and needs one to save it (#346)', async () => {
    const [main] = seedRecipes()
    const old = {
      kind: 'ingredient' as const,
      ingredientId: ING_BROCCOLI,
      always: true,
      amount: null
    }
    const handle = createRecipeMockHandler([
      {
        ...main,
        sides: [
          old
        ]
      }
    ])
    const put = async (side: PreferredSide) => {
      const response = await send(
        handle,
        new Request(url(`/${main.id}`), {
          method: 'PUT',
          body: JSON.stringify({
            ...main,
            sides: [
              side
            ]
          })
        })
      )
      return response.ok ? (await response.json()).sides[0] : response.status
    }
    const shown = await send(handle, new Request(url(`/${main.id}`)))
    expect((await shown.json()).sides).toEqual([
      old
    ])
    expect(await put(old)).toBe(422)
    const withAmount = {
      ...old,
      amount: 400
    }
    expect(await put(withAmount)).toEqual(withAmount)
    expect(await put(old)).toBe(422)
  })

  it('refuses a side without always (#346)', async () => {
    const handle = createRecipeMockHandler()
    for (const side of [
      {
        kind: 'ingredient',
        ingredientId: ING_BROCCOLI,
        amount: 400
      },
      {
        kind: 'recipe',
        recipeId: REC_ROSTAD_BROCCOLI,
        servings: 4
      }
    ]) {
      for (const always of [
        undefined,
        null
      ]) {
        const answer = await send(
          handle,
          post(
            input('Tacos', {
              sides: [
                {
                  ...side,
                  always
                } as unknown as RecipeInput['sides'][number]
              ]
            })
          )
        )
        expect(answer.status).toBe(422)
      }
    }
  })

  it('refuses a side without a valid amount or servings (#338)', async () => {
    const status = async (side: object) =>
      (
        await send(
          createRecipeMockHandler(),
          post(
            input('Tacos', {
              sides: [
                {
                  always: true,
                  ...side
                } as RecipeInput['sides'][number]
              ]
            })
          )
        )
      ).status
    const broccoli = {
      kind: 'ingredient',
      ingredientId: ING_BROCCOLI
    }
    const roasted = {
      kind: 'recipe',
      recipeId: REC_ROSTAD_BROCCOLI
    }
    for (const amount of [
      undefined,
      null,
      0
    ]) {
      expect(
        await status({
          ...broccoli,
          amount
        })
      ).toBe(422)
    }
    expect(
      await status({
        ...broccoli,
        amount: 400
      })
    ).toBe(201)
    expect(
      await status({
        ...roasted,
        servings: 0
      })
    ).toBe(422)
    for (const servings of [
      null,
      6
    ]) {
      expect(
        await status({
          ...roasted,
          servings
        })
      ).toBe(201)
    }
  })
})
