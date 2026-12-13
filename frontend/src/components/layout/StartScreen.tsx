import { Loader2Icon } from 'lucide-react'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'

/**
 * The screen around starting the app, signing in and opening a join link.
 * "Foodie" stays in the same place while only what's under it changes, so
 * going from one step to the next doesn't jump around.
 */
export function StartScreen({ children }: { children?: ReactNode }) {
  const { t } = useTranslation()
  return (
    <main className="flex min-h-dvh flex-col items-center gap-8 px-4 pt-[18vh] pb-8">
      <h1 className="font-semibold text-2xl">{t('app.name')}</h1>
      {children}
    </main>
  )
}

/** A spinner with what's happening, e.g. "Loggar in…". */
export function StartScreenLoading({ label }: { label: string }) {
  return (
    <p
      role="status"
      className="flex items-center gap-2 text-muted-foreground"
    >
      <Loader2Icon
        aria-hidden
        className="size-4 animate-spin"
      />
      {label}
    </p>
  )
}

/** A card under "Foodie", for a question or a message. */
export function StartScreenCard({
  title,
  children
}: {
  title: string
  children: ReactNode
}) {
  return (
    <section
      aria-labelledby="start-screen-card-title"
      className="grid w-full max-w-md gap-4 rounded-lg border bg-background p-6 shadow-sm"
    >
      <h2
        id="start-screen-card-title"
        className="font-semibold text-lg leading-none"
      >
        {title}
      </h2>
      {children}
    </section>
  )
}
