import { Link } from '@tanstack/react-router'
import { useTranslation } from 'react-i18next'
import { ProfileMenu } from './ProfileMenu'

const NAV_LINKS = [
  {
    to: '/',
    labelKey: 'layout.nav.plan'
  },
  {
    to: '/shopping',
    labelKey: 'layout.nav.shopping'
  },
  {
    to: '/recipes',
    labelKey: 'layout.nav.recipes'
  },
  {
    to: '/ingredients',
    labelKey: 'layout.nav.ingredients'
  },
  {
    to: '/freezer',
    labelKey: 'layout.nav.freezer'
  }
] as const

type TopBarProps = {
  /**
   * Offline from a cold start (#106): only the shopping list works, and
   * there's no profile until Clerk has loaded.
   */
  offline?: boolean
}

/** The bar at the top of every signed-in page. */
export function TopBar({ offline = false }: TopBarProps) {
  const { t } = useTranslation()
  const links = offline
    ? NAV_LINKS.filter((link) => link.to === '/shopping')
    : NAV_LINKS
  return (
    <header className="sticky top-0 z-40 border-b bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/80">
      <div className="flex h-14 items-center gap-6 px-8">
        <Link
          to="/"
          className="font-semibold text-lg"
        >
          {t('app.name')}
        </Link>
        <nav
          aria-label={t('layout.nav.label')}
          className="flex min-w-0 flex-1 items-center gap-4 overflow-x-auto whitespace-nowrap text-sm"
        >
          {links.map((link) => (
            <Link
              key={link.to}
              to={link.to}
              className="text-muted-foreground transition-colors hover:text-foreground"
              activeOptions={{
                exact: link.to === '/'
              }}
              activeProps={{
                className: 'font-medium text-foreground'
              }}
            >
              {t(link.labelKey)}
            </Link>
          ))}
        </nav>
        {offline ? null : <ProfileMenu />}
      </div>
    </header>
  )
}
