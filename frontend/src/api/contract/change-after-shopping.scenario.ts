// Changes after shopping (#80): what a change to the plan does to what was
// bought. The answer carries `unusedBought`, and the lists it rebuilt are
// there in the very next request, with `previouslyBought` rows.
import { expect } from 'vitest'
import { amounts, type Kitchen, kitchen, lists, shop } from './kitchen'
import { behaviour, type Household, plusDays, scenario } from './scenario'

/**
 * Lök is perishable, Fisk freezable, Pasta and Salt neither. Gryta needs
 * 200 g Lök, 600 g Fisk, 400 g Pasta and 5 g Salt for 4.
 */
async function stocked(household: Household): Promise<Kitchen> {
  const k = await kitchen(household)
  await k.ingredient('Lök', {
    fresh: true
  })
  await k.ingredient('Fisk', {
    freezerMode: 'wholePack'
  })
  await k.ingredient('Pasta')
  await k.ingredient('Salt')
  await k.recipe('Gryta', {
    Lök: 200,
    Fisk: 600,
    Pasta: 400,
    Salt: 5
  })
  await k.recipe('Soppa', {
    Lök: 100,
    Salt: 5
  })
  return k
}

const dinnerPath = (plan: string, day: string) =>
  `/api/v1/plans/${plan}/days/${day}/dinner`

behaviour('Changes after shopping', () => {
  scenario(
    'a dinner dropped after shopping says what was bought, and the next list has it as bought before',
    async (household) => {
      const k = await stocked(household)
      // Gryta today and a week later: the big list buys week 1 and every dry
      // and freezable item, the second week's list its Lök.
      const plan = await k.plan([
        'Gryta',
        null,
        null,
        null,
        null,
        null,
        null,
        null,
        'Gryta'
      ])
      const [big] = await lists(household)
      expect(big.kind).toBe('big')
      await shop(household, big)

      const dropped = await household.send('DELETE', dinnerPath(plan, k.today))

      expect(dropped.status).toBe(200)
      const warning = dropped.body.unusedBought
      expect(warning.droppedDinners).toEqual([
        {
          date: k.today,
          recipeId: k.recipes.Gryta
        }
      ])
      // Dry goods and the freezable Fisk were bought for the whole plan; the
      // Lök of week 1 is needed again in week 2.
      expect(amounts(warning.items)).toEqual({
        Fisk: 600,
        Pasta: 400,
        Salt: 5
      })
      expect(amounts(warning.mayGoStale)).toEqual({
        Lök: 200
      })
      expect(warning.movedDinners).toEqual([])
      // The rebuild is part of the change: the next request shows it.
      const week2 = (await lists(household))[1]
      expect(
        week2.items.map(({ name, amount, previouslyBought }) => ({
          name,
          amount,
          previouslyBought
        }))
      ).toEqual([
        {
          name: 'Lök',
          amount: 200,
          previouslyBought: true
        }
      ])
      expect(week2.finished).toBe(false)
      // The warning is only in the answer to the change.
      const current = await household.send('GET', '/api/v1/plans/current')
      expect(current.body).not.toHaveProperty('unusedBought')
    }
  )

  scenario(
    'a change that leaves nothing bought over answers null, and so does the edit of a draft',
    async (household) => {
      const k = await stocked(household)
      const plan = await k.plan([
        'Gryta',
        null
      ])
      // Nothing is bought yet.
      const dropped = await household.send('DELETE', dinnerPath(plan, k.today))
      expect(dropped.status).toBe(200)
      expect(dropped.body.unusedBought).toBeNull()
      // A dinner where there was none needs more; nothing is left over.
      const placed = await household.send(
        'PUT',
        dinnerPath(plan, plusDays(k.today, 1)),
        {
          recipeId: k.recipes.Soppa
        }
      )
      expect(placed.status).toBe(200)
      expect(placed.body.unusedBought).toBeNull()
      // A draft has no lists.
      const draft = await household.send('POST', '/api/v1/plans', {
        firstDay: plusDays(k.today, 3),
        lastDay: plusDays(k.today, 4)
      })
      expect(draft.status).toBe(201)
      const draftEdit = await household.send(
        'PUT',
        dinnerPath(draft.body.id, plusDays(k.today, 3)),
        {
          recipeId: k.recipes.Gryta
        }
      )
      expect(draftEdit.status).toBe(200)
      expect(draftEdit.body.unusedBought).toBeNull()
    }
  )

  scenario(
    'a hand-added dinner taken away after shopping says what was bought',
    async (household) => {
      const k = await stocked(household)
      const day = plusDays(k.today, 3)
      const placed = await household.send(
        'PUT',
        `/api/v1/plans/days/${day}/dinner`,
        {
          recipeId: k.recipes.Gryta
        }
      )
      expect(placed.status).toBe(200)
      expect(placed.body.unusedBought).toBeNull()
      await shop(household, (await lists(household))[0])

      const cleared = await household.send(
        'DELETE',
        `/api/v1/plans/days/${day}/dinner`
      )

      expect(cleared.status).toBe(200)
      expect(cleared.body.unusedBought?.droppedDinners).toEqual([
        {
          date: day,
          recipeId: k.recipes.Gryta
        }
      ])
    }
  )

  scenario(
    'clearing the plan after shopping says everything bought for its dinners was left over',
    async (household) => {
      const k = await stocked(household)
      await k.plan([
        'Gryta'
      ])
      await shop(household, (await lists(household))[0])

      const cleared = await household.send(
        'POST',
        '/api/v1/plans/current/clear'
      )

      expect(cleared.status).toBe(200)
      expect(cleared.body.unusedBought.droppedDinners).toEqual([
        {
          date: k.today,
          recipeId: k.recipes.Gryta
        }
      ])
      expect(amounts(cleared.body.unusedBought.items)).toEqual({
        Lök: 200,
        Fisk: 600,
        Pasta: 400,
        Salt: 5
      })
    }
  )
})
