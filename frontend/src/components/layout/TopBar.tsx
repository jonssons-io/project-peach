import { Link } from '@tanstack/react-router'
import { ProfileMenu } from './ProfileMenu'

const NAV_LINKS = [
  {
    to: '/',
    label: 'Planering'
  },
  {
    to: '/shopping',
    label: 'Handla'
  },
  {
    to: '/recipes',
    label: 'Recept'
  },
  {
    to: '/ingredients',
    label: 'Ingredienser'
  },
  {
    to: '/freezer',
    label: 'Frysen'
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
  const links = offline
    ? NAV_LINKS.filter((link) => link.to === '/shopping')
    : NAV_LINKS
  return (
    <header className="sticky top-0 z-40 border-b bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/80">
      <div className="mx-auto flex h-14 max-w-5xl items-center gap-6 px-4">
        <Link
          to="/"
          className="font-semibold text-lg"
        >
          Foodie
        </Link>
        <nav
          aria-label="Huvudmeny"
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
              {link.label}
            </Link>
          ))}
        </nav>
        {offline ? null : <ProfileMenu />}
      </div>
    </header>
  )
}
