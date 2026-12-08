// A ready-made meal is a violet cooking pot, next to the blue freezer
// snowflake, the green fresh leaf, the amber leftover arrow and the rose
// protein drumstick.
import { CookingPotIcon } from 'lucide-react'
import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

export const READY_MEAL_TEXT = 'text-violet-700 dark:text-violet-400'

export function ReadyMealIcon({
  className,
  ...props
}: ComponentProps<typeof CookingPotIcon>) {
  return (
    <CookingPotIcon
      aria-hidden
      className={cn(READY_MEAL_TEXT, className)}
      {...props}
    />
  )
}
