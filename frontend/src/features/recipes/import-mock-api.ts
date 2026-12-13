// A dev stand-in for the recipe import's two endpoints (#249), used only with
// VITE_MOCK_API=true (loaded from mock-api.ts, so it stays out of production).
//
// TODO(#248): `parse-lines` is the line parser the backend hasn't built yet
// (it answers 501). This file's rough parser and matcher go when #248 lands.
// `import` is built (#247) but not released to production yet, so it is
// faked here for trying the review without a backend; remove its sample pages
// once the release is out.

import type { ProblemCode } from '@/api/generated/types.gen'
import type { Ingredient } from '@/features/ingredients/api'
import { sameName } from '@/features/ingredients/labels'
import type { IngredientLineDraft, RecipeDraft } from './api'

function problem(status: number, detail: string, code?: ProblemCode) {
  return Response.json(
    {
      status,
      title: 'Unprocessable Entity',
      detail,
      code
    },
    {
      status,
      headers: {
        'Content-Type': 'application/problem+json'
      }
    }
  )
}

const UNIT_ML: Record<string, number> = {
  ml: 1,
  dl: 100,
  l: 1000,
  msk: 15,
  tsk: 5,
  krm: 1
}

/** Reads one line roughly like the real parser will: a number, a unit, a name. */
export function parseLine(
  text: string,
  ingredients: Ingredient[]
): IngredientLineDraft {
  const trimmed = text.trim()
  const match = trimmed.match(
    /^(ca\s+)?(\d+(?:[.,]\d+)?)\s*(kg|g|ml|dl|l|msk|tsk|krm|st|förp|burkar|burk)?\b\s*(.*)$/i
  )
  const base = {
    text: trimmed,
    heading: false,
    name: null,
    quantity: null,
    unit: null,
    approximate: false,
    measured: null,
    ingredientId: null,
    amount: null,
    flagged: true
  } satisfies IngredientLineDraft
  if (!match) {
    if (trimmed.endsWith(':')) {
      return {
        ...base,
        text: trimmed.slice(0, -1),
        heading: true,
        flagged: false
      }
    }
    return withMatch(
      {
        ...base,
        name: trimmed.replace(/\(.*?\)/g, '').trim()
      },
      ingredients
    )
  }
  const [, approx, number, unitText = '', rest] = match
  const quantity = Number(number.replace(',', '.'))
  const unit = unitText.toLowerCase()
  const name = rest
    .replace(/\(.*?\)|\[.*?\]/g, '')
    .replace(/,.*$/, '')
    .trim()
  const pack = trimmed.match(/[([]à\s*(\d+)\s*(g|ml)/i)
  let measured: IngredientLineDraft['measured'] = null
  if (unit === 'g')
    measured = {
      amount: quantity,
      unit: 'g'
    }
  else if (unit === 'kg')
    measured = {
      amount: quantity * 1000,
      unit: 'g'
    }
  else if (unit in UNIT_ML) {
    measured = {
      amount: quantity * UNIT_ML[unit],
      unit: 'ml'
    }
  } else if (unit === '' || unit === 'st') {
    measured = {
      amount: quantity,
      unit: 'pieces'
    }
  } else if (pack) {
    measured = {
      amount: quantity * Number(pack[1]),
      unit: pack[2].toLowerCase() as 'g' | 'ml'
    }
  }
  return withMatch(
    {
      ...base,
      name,
      quantity,
      unit: (unit === 'st' || unit === '' ? 'pieces' : unit) as never,
      approximate: Boolean(approx),
      measured
    },
    ingredients
  )
}

/** Matches the name to an ingredient and works out the amount. */
function withMatch(
  line: IngredientLineDraft,
  ingredients: Ingredient[]
): IngredientLineDraft {
  const name = (line.name ?? '').toLowerCase()
  const found = name
    ? ingredients.find(
        (i) =>
          sameName(i.name, name) ||
          name.includes(i.name.toLowerCase()) ||
          i.name.toLowerCase().includes(name)
      )
    : undefined
  const amount =
    found && line.measured && line.measured.unit === found.baseUnit
      ? line.measured.amount
      : null
  return {
    ...line,
    ingredientId: found?.id ?? null,
    amount,
    flagged: !line.heading && amount === null
  }
}

/** Sample pages by link, to try each case of the review. */
function samplePage(url: string): string[] | 'coop' | 'none' {
  if (url.includes('coop')) return 'coop'
  if (url.includes('ingen')) return 'none'
  return [
    'Sås:',
    '500 g nötfärs',
    '2 dl grädde',
    '1 dl grädde',
    '200 g grädde',
    '300 g broccoli',
    '2 burkar majs',
    '2 msk sambal oelek (till servering)',
    'salt'
  ]
}

export function createImportMockHandler(getIngredients: () => Ingredient[]) {
  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    if (request.method.toUpperCase() !== 'POST') return undefined

    if (pathname === '/api/v1/recipes/import') {
      const { url = '' } = (await request.json()) as {
        url?: string
      }
      if (/^https?:\/\/(localhost|127\.|10\.|192\.168\.)/i.test(url)) {
        return problem(422, 'The link is not allowed.', 'linkNotAllowed')
      }
      if (url.includes('slow')) {
        // Never answers in time, to try the client's own wait limit.
        await new Promise((resolve) => setTimeout(resolve, 60_000))
      }
      const page = samplePage(url)
      if (page === 'coop') {
        return problem(422, 'The page answered 403.', 'pageNotReadable')
      }
      if (page === 'none') {
        return problem(422, 'No recipe on the page.', 'noRecipeOnPage')
      }
      const big = url.includes('stor')
      const draft: RecipeDraft = {
        name: 'Nötfärssås med broccoli',
        // A page with 24 servings: `servings` is null, `pageServings` isn't.
        servings: big ? null : 4,
        pageServings: big ? 24 : 4,
        cookingMinutes: big ? null : 40,
        instructions: 'Bryn färsen.\nTillsätt grädden och låt sjuda.',
        sourceUrl: url.trim(),
        lines: page.map((text) => parseLine(text, getIngredients()))
      }
      return Response.json(draft)
    }

    if (pathname === '/api/v1/recipes/parse-lines') {
      const { text = '' } = (await request.json()) as {
        text?: string
      }
      const lines = text.split('\n').filter((line) => line.trim() !== '')
      if (lines.length === 0 || lines.length > 100) {
        return problem(422, 'One to 100 lines are needed.')
      }
      return Response.json(
        lines.map((line) => parseLine(line, getIngredients()))
      )
    }
    return undefined
  }
}
