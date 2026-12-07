import { defineConfig } from '@hey-api/openapi-ts'

export default defineConfig({
  // TODO(#88): once #36's contract lands, switch to '../backend/openapi/peach.yaml' once the backend's
  // then delete openapi/peach.draft.yaml.
  input: './openapi/peach.draft.yaml',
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
