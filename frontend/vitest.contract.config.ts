import { defineConfig } from 'vitest/config'
import base from './vitest.config'

// The contract scenarios against the backend (#310): `npm run test:contract`
// with LIVE_API_BASE_URL and LOCAL_JWT_SECRET set, as for the backend's
// integration tests (backend/.env.test). Each scenario makes its own
// household, so they don't clean up after themselves.
export default defineConfig({
  ...base,
  test: {
    ...base.test,
    // Only the scenarios (mergeConfig would add these to the base's list).
    include: [
      'src/**/*.scenario.ts'
    ],
    env: {
      CONTRACT_TARGET: 'backend'
    },
    testTimeout: 30_000
  }
})
