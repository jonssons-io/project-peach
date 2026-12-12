import { useQuery } from '@tanstack/react-query'
import { CircleCheckIcon, SearchIcon, TriangleAlertIcon } from 'lucide-react'
import { useState } from 'react'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { Field } from '@/components/form/Field'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type { Ingredient, ProteinFamily } from '@/features/ingredients/api'
import { FROZEN_TEXT, FrozenIcon } from '@/features/ingredients/icons'
import type { Recipe } from '@/features/recipes/api'
import { recipeEmoji, recipeProtein } from '@/features/recipes/protein'
import { cn } from '@/lib/utils'
import type { Plan } from './api'
import { formatDay, weekdayShort } from './dates'
import { COVERAGE_LABELS, plannedPackLines } from './freezer-packs'
import {
  type SlotCandidate,
  slotCandidatesQueryOptions,
  usePlaceDinner
} from './slot-picker-api'
import { candidateRuleLabel, noSuitableOptionLines } from './slot-rules'

type SlotPickerDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  plan: Plan
  /** YYYY-MM-DD; kept while the drawer animates closed. */
  date?: string
  recipes: Recipe[]
  ingredients?: Ingredient[]
  proteinFamilies?: ProteinFamily[]
}

/** The protein filter's value for recipes without a main protein. */
const NO_PROTEIN = 'none'
/**
 * The protein filter's value for recipes whose main protein has a pack no
 * other day has claimed (#69).
 */
const IN_FREEZER = 'unclaimed'

const collator = new Intl.Collator('sv')

/**
 * The empty-slot picker (#65): every main recipe for a day, fewest broken
 * rules first, with the rules each would break. Picking one places it on
 * the day: an empty day, or a day whose dinner it replaces (#67).
 */
export function SlotPickerDrawer({
  open,
  onOpenChange,
  plan,
  date,
  recipes,
  ingredients = [],
  proteinFamilies = []
}: SlotPickerDrawerProps) {
  const place = usePlaceDinner()
  const setOpen = (next: boolean) => {
    if (!next) place.reset()
    onOpenChange(next)
  }

  return (
    <DrawerShell
      open={open}
      onOpenChange={setOpen}
      title="Välj recept"
      description={
        date
          ? `${weekdayShort(date)} ${formatDay(date)}. Recepten som bryter minst regler står först.`
          : undefined
      }
    >
      {open && date ? (
        <CandidateList
          key={`${plan.id}-${date}`}
          plan={plan}
          date={date}
          recipes={recipes}
          ingredients={ingredients}
          proteinFamilies={proteinFamilies}
          placingId={place.isPending ? place.variables?.recipeId : undefined}
          error={
            place.isError
              ? 'Det gick inte att lägga in receptet. Försök igen.'
              : undefined
          }
          onPick={(recipeId) =>
            place.mutate(
              {
                plan,
                date,
                recipeId
              },
              {
                onSuccess: () => setOpen(false)
              }
            )
          }
        />
      ) : null}
    </DrawerShell>
  )
}

function CandidateList({
  plan,
  date,
  recipes,
  ingredients,
  proteinFamilies,
  placingId,
  error,
  onPick
}: {
  plan: Plan
  date: string
  recipes: Recipe[]
  ingredients: Ingredient[]
  proteinFamilies: ProteinFamily[]
  placingId?: string
  error?: string
  onPick: (recipeId: string) => void
}) {
  const candidates = useQuery(slotCandidatesQueryOptions(plan.id, date))
  const [search, setSearch] = useState('')
  const [protein, setProtein] = useState('')

  const rows = (candidates.data ?? []).flatMap((candidate) => {
    const recipe = recipes.find((r) => r.id === candidate.recipeId)
    return recipe
      ? [
          {
            candidate,
            recipe,
            protein: recipeProtein(recipe, ingredients, proteinFamilies)
          }
        ]
      : []
  })

  // The proteins in use, A–Ö, then recipes without one.
  const proteinOptions = [
    ...new Map(
      rows.flatMap((row) =>
        row.protein
          ? [
              [
                row.protein.ingredient.id,
                row.protein.ingredient.name
              ] as const
            ]
          : []
      )
    )
  ]
    .sort(([, a], [, b]) => collator.compare(a, b))
    .map(([value, label]) => ({
      value,
      label
    }))
  if (rows.some((row) => !row.protein)) {
    proteinOptions.push({
      value: NO_PROTEIN,
      label: 'Utan protein'
    })
  }

  // Why the planner left the day empty, as on the day before (#63).
  const flag = plan.days.find((d) => d.date === date)?.noSuitableOption
  const reasons = flag
    ? noSuitableOptionLines(flag, date, {
        ingredients,
        proteinFamilies
      })
    : []

  const query = search.trim().toLocaleLowerCase('sv')
  const shown = rows.filter(
    (row) =>
      (query === '' ||
        row.recipe.name.toLocaleLowerCase('sv').includes(query)) &&
      (protein === '' ||
        (protein === NO_PROTEIN
          ? !row.protein
          : protein === IN_FREEZER
            ? row.candidate.packs.some(
                (pack) => pack.ingredientId === row.protein?.ingredient.id
              )
            : row.protein?.ingredient.id === protein))
  )

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {reasons.length > 0 ? (
        <section
          aria-labelledby="slot-picker-reasons"
          className="mx-4 mt-4 grid shrink-0 gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-amber-900 text-sm dark:text-amber-200"
        >
          <h3
            id="slot-picker-reasons"
            className="font-medium"
          >
            Därför blev dagen tom
          </h3>
          <ul className="grid list-disc gap-1 pl-5">
            {reasons.map((line) => (
              <li
                key={line}
                className="break-words"
              >
                {line}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <div className="grid shrink-0 gap-3 border-b p-4 sm:grid-cols-2">
        <Field label="Sök">
          {(control) => (
            <div className="relative">
              <SearchIcon
                aria-hidden="true"
                className="-translate-y-1/2 pointer-events-none absolute top-1/2 left-2.5 size-4 text-muted-foreground"
              />
              <Input
                {...control}
                type="search"
                placeholder="Receptets namn"
                className="pl-8"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>
          )}
        </Field>
        <Field label="Protein">
          {(control) => (
            <select
              {...control}
              className="h-9 w-full min-w-0 cursor-pointer rounded-md border border-input bg-transparent px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 md:text-sm dark:bg-input/30"
              value={protein}
              onChange={(event) => setProtein(event.target.value)}
            >
              <option value="">Alla proteiner</option>
              <option value={IN_FREEZER}>I frysen</option>
              {proteinOptions.map((option) => (
                <option
                  key={option.value}
                  value={option.value}
                >
                  {option.label}
                </option>
              ))}
            </select>
          )}
        </Field>
      </div>

      {error ? (
        <p
          role="alert"
          className="shrink-0 px-4 pt-3 text-destructive text-sm"
        >
          {error}
        </p>
      ) : null}

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {candidates.isPending ? (
          <p className="text-muted-foreground text-sm">Laddar recepten…</p>
        ) : candidates.isError ? (
          <div
            role="alert"
            className="grid justify-items-start gap-3 text-sm"
          >
            <p>Det gick inte att hämta recepten.</p>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void candidates.refetch()}
            >
              Försök igen
            </Button>
          </div>
        ) : rows.length === 0 ? (
          <p className="text-muted-foreground text-sm">
            Receptbanken har inga huvudrätter.
          </p>
        ) : shown.length === 0 ? (
          <p className="text-muted-foreground text-sm">
            Inga recept matchar filtret.
          </p>
        ) : (
          <ul
            aria-label="Recept"
            className="grid gap-2"
          >
            {shown.map((row) => (
              <li key={row.recipe.id}>
                <CandidateRow
                  date={date}
                  candidate={row.candidate}
                  recipe={row.recipe}
                  emoji={recipeEmoji(row.recipe.emoji, row.protein)}
                  proteinName={row.protein?.ingredient.name}
                  names={{
                    ingredients,
                    proteinFamilies
                  }}
                  packLines={plannedPackLines(row.candidate.packs, ingredients)}
                  placing={placingId === row.recipe.id}
                  disabled={placingId !== undefined}
                  onPick={() => onPick(row.recipe.id)}
                />
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

function CandidateRow({
  date,
  candidate,
  recipe,
  emoji,
  proteinName,
  names,
  packLines,
  placing,
  disabled,
  onPick
}: {
  date: string
  candidate: SlotCandidate
  recipe: Recipe
  emoji: string
  proteinName?: string
  names: Parameters<typeof candidateRuleLabel>[2]
  /** The unclaimed freezer packs the recipe would use (#69). */
  packLines: string[]
  placing: boolean
  disabled: boolean
  onPick: () => void
}) {
  const lines = candidate.brokenRules.map((rule) =>
    candidateRuleLabel(rule, date, names)
  )
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={onPick}
      className={cn(
        'grid w-full cursor-pointer gap-1.5 rounded-lg border bg-card p-3 text-left outline-none transition-colors hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:cursor-default disabled:opacity-60',
        placing && 'border-primary disabled:opacity-100'
      )}
    >
      <span className="flex items-baseline justify-between gap-3">
        <span className="min-w-0 break-words font-medium text-sm">
          <span aria-hidden="true">{emoji} </span>
          {recipe.name}
        </span>
        <span className="shrink-0 text-muted-foreground text-xs">
          {placing ? 'Lägger in…' : `${recipe.cookingMinutes} min`}
        </span>
      </span>
      {proteinName ? (
        <span className="text-muted-foreground text-xs">{proteinName}</span>
      ) : null}
      <span className="flex flex-wrap items-center gap-1">
        {candidate.coverage !== 'none' ? (
          <span
            className={cn(
              'inline-flex items-center gap-1 rounded-full bg-sky-500/15 px-2 py-0.5 text-xs [&_svg]:size-3 [&_svg]:shrink-0',
              FROZEN_TEXT
            )}
          >
            <FrozenIcon />
            {COVERAGE_LABELS[candidate.coverage]}
          </span>
        ) : null}
        {lines.length > 0 ? (
          <>
            <span className="sr-only">Bryter mot:</span>
            {lines.map((line) => (
              <span
                key={line}
                className="inline-flex max-w-full items-start gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-amber-900 text-xs dark:text-amber-200 [&_svg]:mt-px [&_svg]:size-3 [&_svg]:shrink-0"
              >
                <TriangleAlertIcon aria-hidden="true" />
                <span className="break-words">{line}</span>
              </span>
            ))}
          </>
        ) : (
          <span className="inline-flex items-center gap-1 text-emerald-700 text-xs dark:text-emerald-400 [&_svg]:size-3">
            <CircleCheckIcon aria-hidden="true" />
            Bryter inga regler
          </span>
        )}
      </span>
      {packLines.length > 0 ? (
        <span className="break-words text-muted-foreground text-xs">
          <span className="sr-only">Från frysen: </span>
          {packLines.join(' · ')}
        </span>
      ) : null}
    </button>
  )
}
