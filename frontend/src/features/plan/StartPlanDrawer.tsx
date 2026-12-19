import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import {
  type Plan,
  planLengthSuggestionQueryOptions,
  type StartPlanBody
} from './api'
import { addDays, today } from './dates'
import { HAND_ADDED_WINDOW_DAYS, plannedDaysQueryOptions } from './days-api'
import { usePlanEdit } from './edits'
import { StartPlanForm, type StartPlanFormProps } from './StartPlanForm'

/**
 * The form with the freezer's plan length suggestion (#75), asked for when
 * the drawer opens. A new plan's period is prefilled from it, so the form
 * waits for the answer; without one (the request failed) it opens as usual.
 * Changing a draft's period doesn't wait: the suggestion is only shown.
 */
function SuggestedStartPlanForm(
  props: Omit<StartPlanFormProps, 'suggestion' | 'planned'>
) {
  const { t } = useTranslation()
  const suggestion = useQuery(planLengthSuggestionQueryOptions())
  // The dinners added by hand ahead, which confirming replaces (#136).
  const planned = useQuery(
    plannedDaysQueryOptions(
      today(),
      addDays(today(), HAND_ADDED_WINDOW_DAYS - 1)
    )
  )
  if (!props.period && suggestion.isPending) {
    return (
      <p
        role="status"
        className="p-4 text-muted-foreground text-sm"
      >
        {t('common.loading')}
      </p>
    )
  }
  return (
    <StartPlanForm
      {...props}
      suggestion={suggestion.data}
      planned={planned.data}
    />
  )
}

type StartPlanDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The draft's period, to change it. Leave out to start a new plan. */
  period?: StartPlanBody
  /** The confirmed plan, which a new plan is merged into (#85). */
  confirmed: Plan | null
  /** Called when the proposal is made, to show it (#136). */
  onStarted?: () => void
}

/** The start-plan flow: choose the period, and the app proposes a plan. */
export function StartPlanDrawer({
  open,
  onOpenChange,
  period,
  confirmed,
  onStarted
}: StartPlanDrawerProps) {
  const { t } = useTranslation()
  const start = usePlanEdit()
  const setOpen = (next: boolean) => {
    // A failed attempt isn't shown the next time the drawer opens.
    if (!next) start.reset()
    onOpenChange(next)
  }

  return (
    <DrawerShell
      open={open}
      onOpenChange={setOpen}
      title={
        period
          ? t('planForms.startPlanDrawer.titleEdit')
          : t('planForms.startPlanDrawer.titleNew')
      }
      description={
        period
          ? t('planForms.startPlanDrawer.descriptionEdit')
          : t('planForms.startPlanDrawer.descriptionNew')
      }
    >
      {open ? (
        <SuggestedStartPlanForm
          today={today()}
          period={period}
          confirmed={confirmed}
          saveFailed={start.state.status === 'failed'}
          onCancel={() => setOpen(false)}
          onSubmit={async (value) => {
            if (
              await start.run({
                kind: 'start',
                period: value
              })
            ) {
              setOpen(false)
              onStarted?.()
            }
          }}
        />
      ) : null}
    </DrawerShell>
  )
}
