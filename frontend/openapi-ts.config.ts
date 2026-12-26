import { readFileSync } from 'node:fs'
import { defineConfig } from '@hey-api/openapi-ts'
import { parse } from 'yaml'
import { stubUnused } from './src/api/stubs/391-unused'

export default defineConfig({
  // The backend's contract is the source of truth (see its info.description).
  // TEMPORARY (#391): with the stub's fields. Back to the path alone after.
  input: stubUnused(
    parse(readFileSync('../backend/openapi/peach.yaml', 'utf-8'))
  ),
  output: {
    path: './src/api/generated'
  },
  plugins: [
    {
      name: '@hey-api/typescript',
      enums: 'javascript'
    },
    {
      name: '@hey-api/sdk'
    },
    {
      name: '@tanstack/react-query',
      queryOptions: true,
      mutationOptions: true,
      queryKeys: true
    }
  ]
})
