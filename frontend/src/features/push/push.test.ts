import { describe, expect, it } from 'vitest'
import {
  getPushSupport,
  isIos,
  toApiSubscription,
  urlBase64ToUint8Array
} from './push'

const IPHONE =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1'
const SAMSUNG_CHROME =
  'Mozilla/5.0 (Linux; Android 14; SM-S921B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36'

function fakeWindow({
  userAgent,
  standalone = false,
  push = true
}: {
  userAgent: string
  standalone?: boolean
  push?: boolean
}): Window {
  const navigator = {
    userAgent,
    maxTouchPoints: 5,
    ...(push
      ? {
          serviceWorker: {}
        }
      : {})
  }
  return {
    navigator,
    matchMedia: () => ({
      matches: standalone
    }),
    ...(push
      ? {
          PushManager: {},
          Notification: {}
        }
      : {})
  } as unknown as Window
}

describe('urlBase64ToUint8Array', () => {
  it('decodes base64url without padding', () => {
    // "hi?" -> aGk/ in base64, aGk_ in base64url
    expect([
      ...urlBase64ToUint8Array('aGk_')
    ]).toEqual([
      104,
      105,
      63
    ])
    expect([
      ...urlBase64ToUint8Array('aGk')
    ]).toEqual([
      104,
      105
    ])
  })
})

describe('getPushSupport', () => {
  it('asks iPhone users to install to the Home Screen first', () => {
    expect(
      getPushSupport(
        fakeWindow({
          userAgent: IPHONE,
          push: false
        })
      )
    ).toBe('needs-install')
  })

  it('supports the installed iPhone app', () => {
    expect(
      getPushSupport(
        fakeWindow({
          userAgent: IPHONE,
          standalone: true
        })
      )
    ).toBe('supported')
  })

  it('supports Chrome on Android in the browser', () => {
    expect(
      getPushSupport(
        fakeWindow({
          userAgent: SAMSUNG_CHROME
        })
      )
    ).toBe('supported')
    expect(
      isIos(
        fakeWindow({
          userAgent: SAMSUNG_CHROME
        }).navigator
      )
    ).toBe(false)
  })

  it('reports browsers without the Push API', () => {
    expect(
      getPushSupport(
        fakeWindow({
          userAgent: SAMSUNG_CHROME,
          push: false
        })
      )
    ).toBe('unsupported')
  })
})

describe('toApiSubscription', () => {
  it('keeps the endpoint and keys', () => {
    expect(
      toApiSubscription({
        endpoint: 'https://push.example/abc',
        expirationTime: null,
        keys: {
          p256dh: 'p',
          auth: 'a'
        }
      })
    ).toEqual({
      endpoint: 'https://push.example/abc',
      expirationTime: null,
      keys: {
        p256dh: 'p',
        auth: 'a'
      }
    })
  })

  it('rejects an incomplete subscription', () => {
    expect(() =>
      toApiSubscription({
        endpoint: 'https://push.example/abc'
      })
    ).toThrow()
  })
})
