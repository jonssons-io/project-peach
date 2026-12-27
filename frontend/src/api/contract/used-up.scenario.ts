// What is used up (#395, #403): food that was bought and then put in the
// freezer counts once, as the pack, so it never hides a later need. What is
// eaten needs a day to pass, which only the mock's own tests can do
// (src/features/shopping/used-up.test.ts).
import { expect } from 'vitest'
import { amounts, type Kitchen, kitchen, lists, shop } from './kitchen'
import { behaviour, type Household, plusDays, scenario } from './scenario'

/** A plan with Stek (800 g Fisk) tomorrow, bought and then frozen. */
async function boughtAndFrozen(household: Household): Promise<
  Kitchen & {
    planId: string
  }
> {
  const k = await kitchen(household)
  await k.ingredient('Fisk', {
    freezerMode: 'wholePack'
  })
  await k.recipe('Stek', {
    Fisk: 800
  })
  await k.recipe('Gryta', {
    Fisk: 600
  })
  const planId = await k.plan([
    null,
    'Stek',
    null,
    null
  ])
  await shop(household, (await lists(household))[0])
  await k.pack('Fisk', 800)
  return {
    ...k,
    planId
  }
}

async function place(
  k: Kitchen & {
    planId: string
  },
  offset: number,
  recipe: string
) {
  const placed = await k.household.send(
    'PUT',
    `/api/v1/plans/${k.planId}/days/${plusDays(k.today, offset)}/dinner`,
    {
      recipeId: k.recipes[recipe]
    }
  )
  expect(placed.status, JSON.stringify(placed.body)).toBe(200)
}

behaviour('What is used up after a shop', () => {
  scenario(
    'food that was bought and then frozen does not hide a later dinner’s need',
    async (household) => {
      const k = await boughtAndFrozen(household)
      expect((await lists(household))[0].items).toEqual([])

      await place(k, 2, 'Gryta')

      const [big] = await lists(household)
      expect(amounts(big.items)).toEqual({
        Fisk: 600
      })
      expect(big.finished).toBe(false)
    }
  )

  scenario(
    'food that was bought and frozen for a dropped dinner counts once, as the free pack',
    async (household) => {
      const k = await boughtAndFrozen(household)

      const dropped = await household.send(
        'DELETE',
        `/api/v1/plans/${k.planId}/days/${plusDays(k.today, 1)}/dinner`
      )

      expect(dropped.status).toBe(200)
      // It is in the freezer, so nothing bought is left over.
      expect(dropped.body.unusedBought).toBeNull()
      // The next dinner takes the pack, and nothing is left for the one after.
      await place(k, 2, 'Stek')
      expect((await lists(household))[0].items).toEqual([])
      await place(k, 3, 'Gryta')
      expect(amounts((await lists(household))[0].items)).toEqual({
        Fisk: 600
      })
    }
  )
})
