import { fileURLToPath, URL } from 'node:url'
import viteReact from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// Tests only need path aliases and JSX, not the router plugin. Component
// tests opt into a DOM per file with `// @vitest-environment jsdom`.
export default defineConfig({
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  test: {
    setupFiles: [
      './src/test/setup.ts'
    ],
    // The contract scenarios (src/api/contract) run here against the mock,
    // and against the backend with vitest.contract.config.ts.
    include: [
      'src/**/*.{test,spec}.?(c|m)[jt]s?(x)',
      'src/**/*.scenario.ts'
    ]
  },
  plugins: [
    viteReact()
  ]
})
