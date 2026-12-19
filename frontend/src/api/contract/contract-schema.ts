// Every answer a contract scenario gets, from either adapter, is checked
// against the contract's response schema for its operation and status
// (backend/openapi/peach.yaml, OpenAPI 3.1, so JSON Schema 2020-12).
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import Ajv2020, { type ValidateFunction } from 'ajv/dist/2020'
import addFormats from 'ajv-formats'
import { parse } from 'yaml'

const SPEC_URL = new URL(
  '../../../../backend/openapi/peach.yaml',
  import.meta.url
)

type Json = Record<string, unknown>

interface Spec {
  paths: Record<string, Record<string, Json>>
}

let loaded:
  | {
      spec: Spec
      ajv: Ajv2020
      templates: {
        template: string
        pattern: RegExp
        literals: number
      }[]
      validators: Map<string, ValidateFunction | null>
    }
  | undefined

function load() {
  if (loaded) return loaded
  const spec = parse(readFileSync(fileURLToPath(SPEC_URL), 'utf-8')) as Spec
  // The spec's own keywords (`example`, `discriminator`…) aren't JSON Schema.
  const ajv = new Ajv2020({
    strict: false,
    allErrors: true
  })
  addFormats(ajv)
  ajv.addSchema(spec, 'peach')
  const templates = Object.keys(spec.paths).map((template) => {
    const segments = template.split('/')
    return {
      template,
      pattern: new RegExp(
        `^${segments
          .map((segment) =>
            segment.startsWith('{')
              ? '[^/]+'
              : segment.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
          )
          .join('/')}$`
      ),
      literals: segments.filter((segment) => !segment.startsWith('{')).length
    }
  })
  loaded = {
    spec,
    ajv,
    templates,
    validators: new Map()
  }
  return loaded
}

/** `/api/v1/plans/current` is its own path, not `/api/v1/plans/{planId}`. */
function templateOf(pathname: string): string {
  const matches = load()
    .templates.filter(({ pattern }) => pattern.test(pathname))
    .sort((a, b) => b.literals - a.literals)
  if (matches.length === 0) {
    throw new Error(`${pathname} is not a path of the contract`)
  }
  return matches[0].template
}

const pointer = (...parts: string[]) =>
  parts.map((part) => part.replace(/~/g, '~0').replace(/\//g, '~1')).join('/')

/**
 * Throws, saying what is wrong, when the answer isn't what the contract gives
 * for this operation and status: an undocumented status, or a body that
 * doesn't fit the schema.
 */
export function checkAnswer(
  method: string,
  url: string,
  status: number,
  body: unknown
): void {
  const { spec, ajv, validators } = load()
  const pathname = new URL(url, 'http://contract').pathname
  const template = templateOf(pathname)
  const verb = method.toLowerCase()
  const operation = spec.paths[template][verb] as
    | {
        responses?: Record<string, Json>
      }
    | undefined
  const where = `${method.toUpperCase()} ${template} ${status}`
  if (!operation) throw new Error(`${where}: no such operation`)
  const key = `${where}`
  if (!validators.has(key)) {
    validators.set(key, compile(operation.responses ?? {}, template, verb))
  }
  if (!(String(status) in (operation.responses ?? {}))) {
    throw new Error(`${where}: the contract has no such answer`)
  }
  const validate = validators.get(key)
  if (!validate) return
  if (!validate(body)) {
    throw new Error(
      `${where}: the answer doesn't fit the contract:\n${ajv.errorsText(
        validate.errors,
        {
          separator: '\n'
        }
      )}\n${JSON.stringify(body, null, 2).slice(0, 2000)}`
    )
  }

  function compile(
    responses: Record<string, Json>,
    path: string,
    operationVerb: string
  ): ValidateFunction | null {
    const answer = responses[String(status)]
    if (!answer) return null
    // A shared answer (`$ref: '#/components/responses/…'`) is followed to
    // where its schema is.
    let base = pointer(
      'paths',
      path,
      operationVerb,
      'responses',
      String(status)
    )
    let response = answer
    const ref = answer.$ref
    if (typeof ref === 'string') {
      base = ref.slice(2)
      response = ref
        .slice(2)
        .split('/')
        .reduce<Json>(
          (node, part) =>
            node[part.replace(/~1/g, '/').replace(/~0/g, '~')] as Json,
          spec as unknown as Json
        )
    }
    const content = response.content as Record<string, Json> | undefined
    const mediaType = content && Object.keys(content)[0]
    if (!mediaType || !content[mediaType].schema) return null
    return ajv.compile({
      $ref: `peach#/${base}/${pointer('content', mediaType, 'schema')}`
    })
  }
}
