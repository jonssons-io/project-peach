import { XIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerTitle
} from '@/components/ui/drawer'

type DrawerShellProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description?: string
  children: ReactNode
}

/**
 * The app's side drawer: header with title, description and a close button.
 * The body is `children`, which fills the rest of the height and handles its
 * own scrolling and padding.
 */
export function DrawerShell({
  open,
  onOpenChange,
  title,
  description,
  children
}: DrawerShellProps) {
  const { t } = useTranslation()
  return (
    <Drawer
      direction="right"
      handleOnly
      open={open}
      onOpenChange={onOpenChange}
    >
      <DrawerContent>
        <div className="flex shrink-0 items-start justify-between gap-4 border-b p-4">
          <div className="grid min-w-0 gap-1.5">
            <DrawerTitle>{title}</DrawerTitle>
            {description ? (
              <DrawerDescription>{description}</DrawerDescription>
            ) : null}
          </div>
          <Button
            variant="ghost"
            size="icon"
            aria-label={t('common.close')}
            onClick={() => onOpenChange(false)}
          >
            <XIcon />
          </Button>
        </div>
        <div className="flex min-h-0 flex-1 flex-col">{children}</div>
      </DrawerContent>
    </Drawer>
  )
}
