// Packs held (#20, #135, #277): a planned dinner takes the freezer packs it
// needs out of the freezer's list, and taking the dinner away gives them
// back. A loose pack is held in part.
import { expect } from 'vitest'
import { kitchen } from './kitchen'
import { behaviour, type Household, plusDays, scenario } from './scenario'

/** What the freezer lists: each pack's id with its size and what is held of it. */
async function listed(household: Household) {
  const answer = await household.send('GET', '/api/v1/freezer-packs')
  expect(answer.status).toBe(200)
  return Object.fromEntries(
    (
      answer.body as {
        packs: {
          id: string
          size: number
          heldAmount: number
        }[]
      }[]
    ).flatMap((group) =>
      group.packs.map((pack) => [
        pack.id,
        {
          size: pack.size,
          heldAmount: pack.heldAmount
        }
      ])
    )
  )
}

behaviour('Packs held', () => {
  scenario(
    'a hand-added dinner takes a whole pack out of the freezer, and taking the dinner away gives it back',
    async (household) => {
      const k = await kitchen(household)
      await k.ingredient('Fläskfilé', {
        freezerMode: 'wholePack'
      })
      await k.recipe('Filégryta', {
        Fläskfilé: 600
      })
      const first = await k.pack('Fläskfilé', 600)
      const second = await k.pack('Fläskfilé', 600)
      const day = plusDays(k.today, 3)

      const placed = await household.send(
        'PUT',
        `/api/v1/plans/days/${day}/dinner`,
        {
          recipeId: k.recipes.Filégryta
        }
      )

      expect(placed.status).toBe(200)
      const packs = placed.body.dinner.packs as {
        packId: string
        deducted: boolean
      }[]
      // Which of the two equal packs is the adapter's to pick.
      expect(packs).toHaveLength(1)
      expect(packs[0].deducted).toBe(true)
      const held = packs[0].packId
      expect([
        first,
        second
      ]).toContain(held)
      const left = held === first ? second : first
      expect(await listed(household)).toEqual({
        [left]: {
          size: 600,
          heldAmount: 0
        }
      })

      const cleared = await household.send(
        'DELETE',
        `/api/v1/plans/days/${day}/dinner`
      )

      expect(cleared.status).toBe(200)
      expect(await listed(household)).toEqual({
        [first]: {
          size: 600,
          heldAmount: 0
        },
        [second]: {
          size: 600,
          heldAmount: 0
        }
      })
    }
  )

  scenario(
    'a dinner of the confirmed plan holds part of a loose pack, and the freezer lists what is left',
    async (household) => {
      const k = await kitchen(household)
      await k.ingredient('Tortilla', {
        freezerMode: 'loose',
        baseUnit: 'pieces'
      })
      await k.recipe('Tacos', {
        Tortilla: 8
      })
      const tortillas = await k.pack('Tortilla', 12)

      const plan = await k.plan(
        [
          'Tacos'
        ],
        plusDays(k.today, 1)
      )

      expect(await listed(household)).toEqual({
        [tortillas]: {
          size: 4,
          heldAmount: 8
        }
      })

      const cleared = await household.send(
        'DELETE',
        `/api/v1/plans/${plan}/days/${plusDays(k.today, 1)}/dinner`
      )
      expect(cleared.status).toBe(200)
      expect(await listed(household)).toEqual({
        [tortillas]: {
          size: 12,
          heldAmount: 0
        }
      })
    }
  )
})
