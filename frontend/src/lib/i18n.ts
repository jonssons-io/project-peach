import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'
import { svTranslation } from '@/locales/resources'

export const DEFAULT_LOCALE = 'sv'

declare module 'i18next' {
  interface CustomTypeOptions {
    defaultNS: 'translation'
    resources: {
      translation: typeof svTranslation
    }
  }
}

// Synchronous: the texts are bundled, so `t` works as soon as this module
// has loaded.
void i18n.use(initReactI18next).init({
  resources: {
    sv: {
      translation: svTranslation
    }
  },
  lng: DEFAULT_LOCALE,
  fallbackLng: DEFAULT_LOCALE,
  initAsync: false,
  interpolation: {
    // React already escapes what it renders.
    escapeValue: false
  }
})

/**
 * For code outside React components (label helpers, validators). Call it
 * when the text is needed, never at module top level, so the text follows
 * the current locale. Components use `useTranslation()` instead.
 */
export const t = i18n.t

export default i18n
