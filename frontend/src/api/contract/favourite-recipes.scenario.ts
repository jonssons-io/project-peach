// Favourite recipes (#328): the flag is saved with the recipe, and a request
// from an app that doesn't know it leaves the saved one alone.
import { expect } from 'vitest'
import { kitchen } from './kitchen'
import { behaviour, scenario } from './scenario'

behaviour('Favourite recipes', () => {
  scenario(
    'a recipe is hearted and un-hearted, and keeps its heart when it is left out',
    async (household) => {
      const k = await kitchen(household)
      await k.ingredient('Lök')
      const id = await k.recipe('Soppa', {
        Lök: 100
      })
      const path = `/api/v1/recipes/${id}`
      const { favourite, ...recipe } = (await household.send('GET', path)).body
      expect(favourite).toBe(false)

      const { id: _id, ...input } = recipe
      const saved = async (change: object) => {
        const answer = await household.send('PUT', path, {
          ...input,
          ...change
        })
        expect(answer.status, JSON.stringify(answer.body)).toBe(200)
        const read = await household.send('GET', path)
        expect(read.body.favourite).toBe(answer.body.favourite)
        return answer.body.favourite
      }
      expect(
        await saved({
          favourite: true
        })
      ).toBe(true)
      expect(await saved({})).toBe(true)
      expect(
        await saved({
          favourite: false
        })
      ).toBe(false)
    }
  )
})
