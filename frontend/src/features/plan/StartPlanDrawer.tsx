import { useTranslation } from 'react-i18next'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { type Plan, type StartPlanBody, useStartPlan } from './api'
import { today } from './dates'
import { StartPlanForm } from './StartPlanForm'

type StartPlanDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The draft's period, to change it. Leave out to start a new plan. */
  period?: StartPlanBody
  /** The confirmed plan, which a new plan is merged into (#85). */
  confirmed: Plan | null
}

/** The start-plan flow: choose the period, and the app proposes a plan. */
export function StartPlanDrawer({
  open,
  onOpenChange,
  period,
  confirmed
}: StartPlanDrawerProps) {
  const { t } = useTranslation()
  const start = useStartPlan()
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
        <StartPlanForm
          today={today()}
          period={period}
          confirmed={confirmed}
          saveFailed={start.isError}
          onCancel={() => setOpen(false)}
          onSubmit={async (value) => {
            try {
              await start.mutateAsync(value)
              setOpen(false)
            } catch {
              // Shown through start.isError.
            }
          }}
        />
      ) : null}
    </DrawerShell>
  )
}
