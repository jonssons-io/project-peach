import { defineConfig } from '@hey-api/openapi-ts'

export default defineConfig({
  // The backend's contract is the source of truth (see its info.description).
  input: '../backend/openapi/peach.yaml',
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
