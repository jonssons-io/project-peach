// TEMPORARY stub of #391, for #384: adds the fields that say what no recipe
// uses to the parsed contract, so the client is generated with them before the
// backend has them. When #391 is in backend/openapi/peach.yaml, delete this
// file, take it out of openapi-ts.config.ts and run `npm run api:generate`.

type Schema = {
  properties?: Record<string, unknown>
  required?: string[]
  allOf?: Schema[]
}

type Contract = {
  components: {
    schemas: Record<string, Schema>
  }
}

const unusedIngredient = {
  description:
    'Why the planner never uses the ingredient, or null when it does. Worked out on read, and ignored if sent.',
  oneOf: [
    {
      $ref: '#/components/schemas/UnusedIngredient'
    },
    {
      type: 'null'
    }
  ]
}

function addField(schema: Schema, field: unknown) {
  schema.properties = {
    ...schema.properties,
    unused: field
  }
  schema.required = [
    ...(schema.required ?? []),
    'unused'
  ]
}

/** The part of an `allOf` that has the answer's own fields, such as `id`. */
function answerPart(schema: Schema): Schema {
  const part = schema.allOf?.find((s) => s.properties?.id)
  if (!part) throw new Error('The contract changed: no part with an id')
  return part
}

export function stubUnused<T>(contract: T): T {
  const { schemas } = (contract as Contract).components
  if (schemas.UnusedIngredient) {
    throw new Error('#391 is in the contract: remove the stub')
  }
  schemas.UnusedIngredient = {
    type: 'object',
    description: 'Why the planner never uses an ingredient.',
    properties: {
      sides: {
        type: 'array',
        description:
          'The side recipes that have the ingredient in their lines, all of them `unused`, sorted by name A–Ö. Empty when no recipe has the ingredient.',
        items: {
          type: 'object',
          properties: {
            recipeId: {
              type: 'string',
              format: 'uuid'
            },
            name: {
              type: 'string'
            }
          },
          required: [
            'recipeId',
            'name'
          ]
        }
      }
    },
    required: [
      'sides'
    ]
  } as Schema
  addField(answerPart(schemas.Ingredient), unusedIngredient)
  addField(schemas.FreezerPackGroup, unusedIngredient)
  addField(answerPart(schemas.Recipe), {
    type: 'boolean',
    description:
      '`true` for a side recipe that no main has among its `sides`. Always `false` for a main. Worked out on read, and ignored if sent.'
  })
  return contract
}
