import i18n from '@/lib/i18n'
import { tk } from './tk'

// Tests run without a locale, so `t` returns the key (and its values)
// instead of the Swedish text: wording can change without breaking tests.
// `tk('key', values)` builds the same string for assertions.
i18n.removeResourceBundle('sv', 'translation')
i18n.options.parseMissingKeyHandler = (
  key: string,
  _defaultValue?: string,
  options?: Record<string, unknown>
) => tk(key as never, options)
