import { createHash } from 'node:crypto'
import { readdirSync, readFileSync } from 'node:fs'
import { join, relative, sep } from 'node:path'
import type { Plugin } from 'vite'

const TEMPLATE = new URL('./sw.js', import.meta.url)

/**
 * The URLs the service worker keeps on the phone (#106): index.html, every
 * built file and the public files. Source maps and the worker itself are
 * left out.
 */
export function precacheUrls(files: string[]): string[] {
  const urls = files
    .map((file) => `/${file.split(sep).join('/')}`)
    .filter((url) => !url.endsWith('.map') && url !== '/sw.js')
  return [
    ...new Set([
      '/index.html',
      ...urls
    ])
  ].sort()
}

/** The worker with its file list and version filled in; empty in dev. */
export function renderServiceWorker(
  template: string,
  precache: string[] | null
): string {
  const version = precache
    ? createHash('sha256')
        .update(template)
        .update(precache.join('\n'))
        .digest('hex')
        .slice(0, 12)
    : 'dev'
  return [
    `self.__FOODIE_PRECACHE__ = ${JSON.stringify(precache)}`,
    `self.__FOODIE_VERSION__ = ${JSON.stringify(version)}`,
    '',
    template
  ].join('\n')
}

function listFiles(dir: string): string[] {
  return readdirSync(dir, {
    recursive: true,
    withFileTypes: true
  })
    .filter((entry) => entry.isFile())
    .map((entry) => relative(dir, join(entry.parentPath, entry.name)))
}

/**
 * Serves /sw.js: in dev without caching, so edits always show; in the build
 * with the list of built files, so the installed app opens offline.
 */
export function serviceWorker(): Plugin {
  let publicDir = ''
  return {
    name: 'foodie-service-worker',
    configResolved(config) {
      publicDir = config.publicDir
    },
    configureServer(server) {
      server.middlewares.use('/sw.js', (_req, res) => {
        res.setHeader('Content-Type', 'text/javascript')
        res.setHeader('Cache-Control', 'no-cache')
        res.end(renderServiceWorker(readFileSync(TEMPLATE, 'utf8'), null))
      })
    },
    generateBundle: {
      // After index.html is added to the bundle.
      order: 'post',
      handler(_options, bundle) {
        const files = [
          ...Object.keys(bundle),
          ...(publicDir ? listFiles(publicDir) : [])
        ]
        this.emitFile({
          type: 'asset',
          fileName: 'sw.js',
          source: renderServiceWorker(
            readFileSync(TEMPLATE, 'utf8'),
            precacheUrls(files)
          )
        })
      }
    }
  }
}
