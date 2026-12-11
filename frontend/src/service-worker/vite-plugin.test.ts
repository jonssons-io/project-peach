import { describe, expect, it } from 'vitest'
import { precacheUrls, renderServiceWorker } from './vite-plugin'

describe('precacheUrls', () => {
  it('lists index.html, the built files and the public files', () => {
    expect(
      precacheUrls([
        'assets/index-abc.js',
        'assets/index-abc.js.map',
        'assets/index-def.css',
        'index.html',
        'icons/icon-192.png',
        'sw.js'
      ])
    ).toEqual([
      '/assets/index-abc.js',
      '/assets/index-def.css',
      '/icons/icon-192.png',
      '/index.html'
    ])
  })
})

describe('renderServiceWorker', () => {
  it('fills in the files and a version that changes with them', () => {
    const one = renderServiceWorker('// worker', [
      '/index.html'
    ])
    const two = renderServiceWorker('// worker', [
      '/index.html',
      '/assets/a.js'
    ])
    expect(one).toContain('self.__FOODIE_PRECACHE__ = ["/index.html"]')
    expect(one).toMatch(/self.__FOODIE_VERSION__ = "[0-9a-f]{12}"/)
    expect(one.split('\n')[1]).not.toEqual(two.split('\n')[1])
    expect(one.endsWith('// worker')).toBe(true)
  })

  it('caches nothing in dev', () => {
    expect(renderServiceWorker('// worker', null)).toContain(
      'self.__FOODIE_PRECACHE__ = null'
    )
  })
})
