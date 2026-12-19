// The two adapters of the contract a scenario runs against (#310): the
// in-memory mock (VITE_MOCK_API=true) and the backend over HTTP. Each
// scenario gets a household of its own on either.
import { createHmac, randomUUID } from 'node:crypto'
import { vi } from 'vitest'
import { createMockApi } from '@/api/mocks'
import { today } from '@/features/plan/dates'
import { checkAnswer } from './contract-schema'

export interface Answer {
  status: number
  // biome-ignore lint/suspicious/noExplicitAny: scenarios read answers as JSON
  body: any
}

/** One household on one adapter. Every answer is checked against the contract. */
export interface Household {
  /** Today where the household is (the backend's day is Stockholm's). */
  today: string
  send(method: string, path: string, body?: unknown): Promise<Answer>
}

export interface Target {
  name: 'mock' | 'backend'
  household(): Promise<Household>
}

async function answerOf(
  method: string,
  path: string,
  response: Response
): Promise<Answer> {
  const text = await response.text()
  const body = text ? JSON.parse(text) : null
  checkAnswer(method, path, response.status, body)
  return {
    status: response.status,
    body
  }
}

function json(method: string, body: unknown): RequestInit {
  return {
    method,
    body: body === undefined ? undefined : JSON.stringify(body),
    headers: {
      'Content-Type': 'application/json'
    }
  }
}

/** A fresh `createMockApi` with nothing in it, as a new household. */
export const mockTarget: Target = {
  name: 'mock',
  async household() {
    // The settings mock keeps them in localStorage, which is one household's.
    vi.stubGlobal('localStorage', memoryStorage())
    const api = await createMockApi({
      seed: 'empty',
      companion: false
    })
    return {
      today: today(),
      async send(method, path, body) {
        const response = await api(
          new Request(`http://mock${path}`, json(method, body))
        )
        if (!response) throw new Error(`The mock has no ${method} ${path}`)
        return answerOf(method, path, response)
      }
    }
  }
}

/**
 * The backend at LIVE_API_BASE_URL, with a token for a new organization
 * signed with LOCAL_JWT_SECRET, as the backend's integration tests do: the
 * household is made on its first request.
 */
export const backendTarget: Target = {
  name: 'backend',
  async household() {
    const base = required('LIVE_API_BASE_URL').replace(/\/$/, '')
    const token = localToken(
      required('LOCAL_JWT_SECRET'),
      'user_contract',
      `org_contract_${randomUUID().replace(/-/g, '')}`
    )
    return {
      today: stockholmToday(),
      async send(method, path, body) {
        const init = json(method, body)
        const response = await fetch(`${base}${path}`, {
          ...init,
          headers: {
            ...init.headers,
            Authorization: `Bearer ${token}`
          }
        })
        return answerOf(method, path, response)
      }
    }
  }
}

function required(name: string): string {
  const value = process.env[name]
  if (!value) throw new Error(`${name} is not set (see backend/.env.test)`)
  return value
}

/** An HS256 token shaped like a Clerk session token (backend tests/conftest.py). */
function localToken(secret: string, userId: string, orgId: string): string {
  const now = Math.floor(Date.now() / 1000)
  const part = (value: object) =>
    Buffer.from(JSON.stringify(value)).toString('base64url')
  const unsigned = `${part({
    alg: 'HS256',
    typ: 'JWT'
  })}.${part({
    sub: userId,
    iat: now,
    exp: now + 3600,
    v: 2,
    o: {
      id: orgId,
      rol: 'admin'
    }
  })}`
  const signature = createHmac('sha256', secret)
    .update(unsigned)
    .digest('base64url')
  return `${unsigned}.${signature}`
}

function stockholmToday(): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Europe/Stockholm'
  }).format(new Date())
}

function memoryStorage(): Storage {
  const items = new Map<string, string>()
  return {
    get length() {
      return items.size
    },
    clear: () => items.clear(),
    getItem: (key) => items.get(key) ?? null,
    key: (index) =>
      [
        ...items.keys()
      ][index] ?? null,
    removeItem: (key) => {
      items.delete(key)
    },
    setItem: (key, value) => {
      items.set(key, String(value))
    }
  }
}
