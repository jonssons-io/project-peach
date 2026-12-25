// Plan edits (#326): every change to what the household's days eat, from the
// plan view, the calendar and the drawers. A caller names the edit; this
// module picks the endpoint (a plan's day or a hand-added day), sends it in
// the shopping lane, and puts the answered plan in the cache. What the edit
// makes stale is `planEdit` in src/api/stale.ts, and the warning about bought
// goods it leaves unused is `afterChangeAnswer` (unused-bought.ts): the app's
// QueryClient runs both for every mutation, so nothing here lists queries.
//
// An edit is plain data, so one made offline is saved with the offline cache
// and sent after a reload: `registerPlanEdits` gives the app's QueryClient
// these options as the defaults for `PLAN_EDIT_KEY`. It isn't shown before the
// server has it. A failed edit is shown by what made it (`usePlanEdit`); one
// nobody watches any more, after a reload or once its drawer was closed, is
// told by DroppedChangesNotice instead (#334).
//
// What the server refuses, and why, is the contract's (its 409 and 422
// codes, see problemCode); the contract scenarios check those rules.
//
// Words used here are in CONTEXT.md (Plan edit, Plan, Event, Lane).
import {
  type Mutation,
  type MutationOptions,
  matchMutation,
  type QueryClient,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import { reportDropped } from '@/api/change-queue'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  PlanEventInput,
  PlanWithUnusedBought,
  ProblemCode
} from '@/api/generated/types.gen'
import { problemCode } from '@/api/problem'
import { retryQueuedChange } from '@/api/retry'
import { SHOPPING_QUEUE } from '@/features/shopping/api'
import {
  type CurrentPlans,
  currentPlansQueryOptions,
  type PlanDayExtra,
  type PlanDaySides,
  type StartPlanBody
} from './api'

/** A change to what the household's days eat. */
export type PlanEdit =
  /** Starts a draft for a period, replacing the household's draft. */
  | {
      kind: 'start'
      period: StartPlanBody
    }
  /** Confirms a draft, merging it into the active plan (#85). */
  | {
      kind: 'confirm'
      planId: string
    }
  | {
      kind: 'discard'
      planId: string
    }
  /** Clears every planned dinner from today on (#139). */
  | {
      kind: 'clearAll'
    }
  /** Swaps two days' dinners, or moves one to an empty day (#67). */
  | {
      kind: 'swap'
      planId: string
      from: string
      to: string
    }
  /** Replaces a day's dinner with another recipe that passes its rules (#67). */
  | {
      kind: 'reroll'
      planId: string
      date: string
    }
  /** Puts a main recipe on a day of a plan, or, with no plan, on any day from today on (#136). */
  | {
      kind: 'place'
      planId?: string
      date: string
      recipeId: string
    }
  /** Takes a day's dinner away. A hand-added day is gone afterwards. */
  | {
      kind: 'clear'
      planId?: string
      date: string
    }
  /** Sets a day's sides, all of them at once (#73, #338). */
  | {
      kind: 'side'
      planId: string
      date: string
      sides: PlanDaySides['sides']
    }
  /** Picks where a cooking day's extra servings go (#71). */
  | {
      kind: 'extra'
      planId: string
      date: string
      extra: PlanDayExtra
    }
  /** Eats ready-made boxes on a day: a need-leftovers event from the freezer (#61). */
  | {
      kind: 'takeFromFreezer'
      date: string
      mealIds: string[]
    }
  /** Adds an event, or changes it when `eventId` is given. */
  | {
      kind: 'saveEvent'
      eventId?: string
      input: PlanEventInput
    }
  | {
      kind: 'deleteEvent'
      eventId: string
    }

/**
 * The mutation key plan edits are saved under in the offline cache. Changing
 * it loses edits still waiting on phones (bump the cache buster then).
 */
export const PLAN_EDIT_KEY = [
  'plan-edit'
] as const

/** Sends one edit to the endpoint it belongs to. Throws what the generated client throws. */
async function send(edit: PlanEdit): Promise<unknown> {
  const options = {
    throwOnError: true
  } as const
  switch (edit.kind) {
    case 'start':
      return (
        await sdk.createPlan({
          body: edit.period,
          ...options
        })
      ).data
    case 'confirm':
      return (
        await sdk.confirmPlan({
          path: {
            planId: edit.planId
          },
          ...options
        })
      ).data
    case 'discard':
      await sdk.deletePlan({
        path: {
          planId: edit.planId
        },
        ...options
      })
      return undefined
    case 'clearAll':
      return (await sdk.clearCurrentPlans(options)).data
    case 'swap':
      return (
        await sdk.swapPlanDays({
          path: {
            planId: edit.planId
          },
          body: {
            from: edit.from,
            to: edit.to
          },
          ...options
        })
      ).data
    case 'reroll':
      return (
        await sdk.rerollPlanDay({
          path: {
            planId: edit.planId,
            date: edit.date
          },
          ...options
        })
      ).data
    case 'place': {
      const body = {
        recipeId: edit.recipeId
      }
      return edit.planId
        ? (
            await sdk.setPlanDayDinner({
              path: {
                planId: edit.planId,
                date: edit.date
              },
              body,
              ...options
            })
          ).data
        : (
            await sdk.setDayDinner({
              path: {
                date: edit.date
              },
              body,
              ...options
            })
          ).data
    }
    case 'clear':
      return edit.planId
        ? (
            await sdk.clearPlanDayDinner({
              path: {
                planId: edit.planId,
                date: edit.date
              },
              ...options
            })
          ).data
        : (
            await sdk.clearDayDinner({
              path: {
                date: edit.date
              },
              ...options
            })
          ).data
    case 'side':
      return (
        await sdk.setPlanDaySides({
          path: {
            planId: edit.planId,
            date: edit.date
          },
          body: {
            sides: edit.sides
          },
          ...options
        })
      ).data
    case 'extra':
      return (
        await sdk.setPlanDayExtra({
          path: {
            planId: edit.planId,
            date: edit.date
          },
          body: edit.extra,
          ...options
        })
      ).data
    case 'takeFromFreezer':
      return (
        await sdk.createEvent({
          body: {
            date: edit.date,
            kind: 'needLeftovers',
            source: {
              from: 'freezer',
              mealIds: edit.mealIds
            },
            note: null
          },
          ...options
        })
      ).data
    case 'saveEvent':
      return edit.eventId
        ? (
            await sdk.updateEvent({
              path: {
                eventId: edit.eventId
              },
              body: edit.input,
              ...options
            })
          ).data
        : (
            await sdk.createEvent({
              body: edit.input,
              ...options
            })
          ).data
    case 'deleteEvent':
      return (
        await sdk.deleteEvent({
          path: {
            eventId: edit.eventId
          },
          ...options
        })
      ).data
  }
}

/** The edits a plan's day answers with the whole plan, which is shown at once. */
const ANSWERS_WITH_PLAN = new Set<PlanEdit['kind']>([
  'swap',
  'reroll',
  'side',
  'extra'
])

function answersWithPlan(edit: PlanEdit): boolean {
  return (
    ANSWERS_WITH_PLAN.has(edit.kind) ||
    ((edit.kind === 'place' || edit.kind === 'clear') && !!edit.planId)
  )
}

/**
 * The options of every plan edit: the hook's, and the app's QueryClient's
 * defaults for an edit sent after a reload.
 */
export function planEditOptions(
  queryClient: QueryClient
): MutationOptions<unknown, Error, PlanEdit> {
  return {
    mutationKey: PLAN_EDIT_KEY,
    mutationFn: send,
    // Sent in order with ticks and Handla klart (#81 review): what the
    // server works out from an edit depends on what was bought before it.
    scope: SHOPPING_QUEUE,
    // Waits on the phone while offline, as a queued change does.
    networkMode: 'online',
    // A dropped signal and an expired token are tried again, as for any
    // queued change; the server's own refusal is final.
    retry: retryQueuedChange,
    meta: {
      change: 'planEdit'
    },
    onSuccess: (answer, edit) => {
      if (!answersWithPlan(edit)) return
      const { unusedBought: _, ...plan } = answer as PlanWithUnusedBought
      queryClient.setQueryData<CurrentPlans>(
        currentPlansQueryOptions().queryKey,
        (current) =>
          current && {
            ...current,
            [plan.status]: plan
          }
      )
    }
  }
}

/**
 * Sets plan edits up on the app's QueryClient: their defaults, so one saved
 * offline is sent after a reload, and the notice for a failed edit that
 * nobody watches any more.
 */
export function registerPlanEdits(queryClient: QueryClient): void {
  queryClient.setMutationDefaults(PLAN_EDIT_KEY, planEditOptions(queryClient))
  // How many `usePlanEdit`s show each edit. One shows only its latest, so an
  // earlier edit it made is no longer watched either.
  const watchers = new WeakMap<Mutation, number>()
  queryClient.getMutationCache().subscribe((event) => {
    const { mutation } = event
    if (
      !mutation ||
      !matchMutation(
        {
          mutationKey: PLAN_EDIT_KEY
        },
        mutation
      )
    )
      return
    const watching = watchers.get(mutation) ?? 0
    if (event.type === 'observerAdded') watchers.set(mutation, watching + 1)
    else if (event.type === 'observerRemoved')
      watchers.set(mutation, watching - 1)
    else if (
      event.type === 'updated' &&
      event.action.type === 'error' &&
      watching === 0
    )
      reportDropped(queryClient, event.action.error, 'planPage.editDropped')
  })
}

/** The latest edit of one `usePlanEdit`. */
export type PlanEditState =
  | {
      status: 'idle'
    }
  /** Being sent, or waiting for a signal. */
  | {
      status: 'pending'
      edit: PlanEdit
    }
  /** The server refused it, or it couldn't be sent. */
  | {
      status: 'failed'
      edit: PlanEdit
      problem: ProblemCode | undefined
    }

/**
 * Makes plan edits. `run` settles once the edit is saved and what's on screen
 * has been read again, true when it was saved; it never throws. `state` is
 * the latest run's: a new run replaces the last one's failure.
 */
export function usePlanEdit(): {
  run: (edit: PlanEdit) => Promise<boolean>
  state: PlanEditState
  reset: () => void
} {
  const queryClient = useQueryClient()
  const mutation = useMutation(planEditOptions(queryClient))
  const edit = mutation.variables
  const state: PlanEditState =
    mutation.isPending && edit
      ? {
          status: 'pending',
          edit
        }
      : mutation.isError && edit
        ? {
            status: 'failed',
            edit,
            problem: problemCode(mutation.error)
          }
        : {
            status: 'idle'
          }
  return {
    run: (next) =>
      mutation.mutateAsync(next).then(
        () => true,
        () => false
      ),
    state,
    reset: mutation.reset
  }
}
