import { describe, expect, it } from 'vitest'
import { REC_WRAPS } from '@/api/mock-ids'
import type { RecipeInput } from './api'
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
  }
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
            ingredientId: `ingredient-${i}`
          }))
        })
      )
    )
    expect(sides.status).toBe(422)
  })

  it('refuses to delete a recipe that is in use with 409 inUse (#173)', async () => {
    const handle = createRecipeMockHandler(undefined, undefined, {
      inUse: (id) => id === REC_WRAPS
    })
    const refused = await send(
      handle,
      new Request(url(`/${REC_WRAPS}`), {
        method: 'DELETE'
      })
    )
    expect(refused.status).toBe(409)
    expect((await refused.json()).code).toBe('inUse')
  })
})
