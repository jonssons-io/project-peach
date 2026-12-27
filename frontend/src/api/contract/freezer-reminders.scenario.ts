// The monthly freezer reminder's preference (#392): on until the member saves
// otherwise. When a push is sent, and to whom, is the backend's own tests'.
import { expect } from 'vitest'
import { behaviour, scenario } from './scenario'

const PATH = '/api/v1/push/freezer-reminders'

behaviour('Freezer reminders', () => {
  scenario('are on by default, and keep what is saved', async (household) => {
    const read = async () => (await household.send('GET', PATH)).body
    expect(await read()).toEqual({
      enabled: true
    })
    const saved = await household.send('PUT', PATH, {
      enabled: false
    })
    expect(saved).toEqual({
      status: 200,
      body: {
        enabled: false
      }
    })
    expect(await read()).toEqual({
      enabled: false
    })
    await household.send('PUT', PATH, {
      enabled: true
    })
    expect(await read()).toEqual({
      enabled: true
    })
  })
})
