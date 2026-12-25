// The favourite gap (#328): a favourite is spaced by it instead of the recipe
// gap, before and after, shorter or longer. It is the same `recipeGap` rule.
import { expect } from 'vitest'
import { kitchen } from './kitchen'
import { behaviour, plusDays, scenario } from './scenario'

behaviour('The favourite gap', () => {
  scenario(
    'is 14 days to start with, and is kept when it is left out',
    async (household) => {
      const path = '/api/v1/settings'
      const { favouriteRecipeGapDays, ...settings } = (
        await household.send('GET', path)
      ).body
      expect(favouriteRecipeGapDays).toBe(14)
      const saved = await household.send('PUT', path, {
        ...settings,
        favouriteRecipeGapDays: 5
      })
      expect(saved.body.favouriteRecipeGapDays).toBe(5)
      const without = await household.send('PUT', path, settings)
      expect(without.status, JSON.stringify(without.body)).toBe(200)
      expect(without.body.favouriteRecipeGapDays).toBe(5)
    }
  )

  scenario(
    'replaces the recipe gap for a favourite, on the days before and after',
    async (household) => {
      const k = await kitchen(household)
      await k.ingredient('Lök')
      const id = await k.recipe('Soppa', {
        Lök: 100
      })
      const plan = await k.plan([
        null,
        'Soppa',
        null
      ])
      const { id: _id, ...recipe } = (
        await household.send('GET', `/api/v1/recipes/${id}`)
      ).body
      const settings = (await household.send('GET', '/api/v1/settings')).body

      /** Whether the soup is too close on the day before and the day after. */
      const tooClose = async (
        favourite: boolean,
        recipeGapDays: number,
        favouriteRecipeGapDays: number
      ) => {
        const hearted = await household.send('PUT', `/api/v1/recipes/${id}`, {
          ...recipe,
          favourite
        })
        expect(hearted.status, JSON.stringify(hearted.body)).toBe(200)
        const saved = await household.send('PUT', '/api/v1/settings', {
          ...settings,
          recipeGapDays,
          favouriteRecipeGapDays
        })
        expect(saved.status, JSON.stringify(saved.body)).toBe(200)
        const days = [
          k.today,
          plusDays(k.today, 2)
        ].map(async (day) => {
          const answer = await household.send(
            'GET',
            `/api/v1/plans/${plan}/days/${day}/candidates`
          )
          expect(answer.status, JSON.stringify(answer.body)).toBe(200)
          const soup = answer.body.find(
            (candidate: { recipeId: string }) => candidate.recipeId === id
          )
          return soup.brokenRules.some(
            (broken: { rule: string }) => broken.rule === 'recipeGap'
          )
        })
        return Promise.all(days)
      }

      expect(await tooClose(false, 7, 0)).toEqual([
        true,
        true
      ])
      expect(await tooClose(true, 7, 0)).toEqual([
        false,
        false
      ])
      expect(await tooClose(true, 0, 7)).toEqual([
        true,
        true
      ])
      expect(await tooClose(false, 0, 7)).toEqual([
        false,
        false
      ])
    }
  )
})
