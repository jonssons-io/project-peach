import { expect, it } from 'vitest'
import { freezerPacksQueryOptions } from '@/features/freezer/api'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import { currentPlansQueryOptions } from './api'

// The backend's pass changes the packs and the boxes without a request from
// us, so they are re-read on an interval, and after the offline queue
// (`afterQueueDrain`, src/api/stale.test.ts) (#277).
it('reads the plan, the packs and the boxes again on an interval', () => {
  for (const options of [
    currentPlansQueryOptions(),
    freezerPacksQueryOptions(),
    freezerMealsQueryOptions()
  ]) {
    expect(options.refetchInterval).toBe(60_000)
  }
})
