import { Link } from '@tanstack/react-router'
import { ProfileMenu } from './ProfileMenu'

/** The bar at the top of every signed-in page. */
export function TopBar() {
  return (
    <header className="sticky top-0 z-40 border-b bg-background/95 backdrop-blur supports-[backdrop-filter]:bg-background/80">
      <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4">
        <Link
          to="/"
          className="font-semibold text-lg"
        >
          Foodie
        </Link>
        <ProfileMenu />
      </div>
    </header>
  )
}
