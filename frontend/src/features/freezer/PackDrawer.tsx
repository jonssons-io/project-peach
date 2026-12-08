import { useQuery } from '@tanstack/react-query'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { Button } from '@/components/ui/button'
import { ingredientsQueryOptions } from '@/features/ingredients/api'
import { type FreezerPack, useSaveFreezerPack } from './api'
import { PackForm } from './PackForm'

type PackDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The pack to edit. Leave out to add new packs. */
  pack?: FreezerPack
  /** Preselects the ingredient of new packs. */
  ingredientId?: string
}

/** Adds packs to the freezer, or edits one, in a drawer. */
export function PackDrawer({
  open,
  onOpenChange,
  pack,
  ingredientId
}: PackDrawerProps) {
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title={pack ? 'Redigera förpackning' : 'Lägg i frysen'}
      description={
        pack
          ? 'Ändra storlek eller ingrediens.'
          : 'Frysen delas av hela hushållet.'
      }
    >
      {open ? (
        <PackPanel
          pack={pack}
          ingredientId={ingredientId}
          onClose={() => onOpenChange(false)}
        />
      ) : null}
    </DrawerShell>
  )
}

function PackPanel({
  pack,
  ingredientId,
  onClose
}: {
  pack?: FreezerPack
  ingredientId?: string
  onClose: () => void
}) {
  const ingredients = useQuery(ingredientsQueryOptions())
  const save = useSaveFreezerPack()

  if (ingredients.isPending) {
    return <p className="p-4 text-muted-foreground text-sm">Laddar…</p>
  }

  if (ingredients.isError) {
    return (
      <div
        role="alert"
        className="grid justify-items-start gap-3 p-4 text-sm"
      >
        <p>Det gick inte att hämta ingredienserna.</p>
        <Button
          variant="outline"
          onClick={() => void ingredients.refetch()}
        >
          Försök igen
        </Button>
      </div>
    )
  }

  return (
    <PackForm
      pack={pack}
      initialIngredientId={ingredientId}
      ingredients={ingredients.data}
      saveFailed={save.isError}
      onCancel={onClose}
      onSubmit={async ({ input, count }) => {
        try {
          await save.mutateAsync(
            pack
              ? {
                  id: pack.id,
                  input
                }
              : {
                  input,
                  count
                }
          )
          onClose()
        } catch {
          // Shown through save.isError.
        }
      }}
    />
  )
}
