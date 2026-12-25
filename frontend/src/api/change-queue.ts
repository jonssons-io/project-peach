// The offline change queue (#314). A change the user makes is queued on the
// phone and sent when there is a signal, also after a reload. Changes in one
// lane are sent one at a time, in the order they were made. Until the server
// has them, they are shown on top of the data they change. A change that can
// never be saved is dropped, and DroppedChangesNotice says so.
//
// Words used here are in CONTEXT.md (Queued change, Lane, Dropped change).
import {
  MutationObserver,
  type QueryClient,
  type QueryKey,
  useMutation,
  useMutationState,
  useQueryClient
} from '@tanstack/react-query'
import type { ParseKeys } from 'i18next'
import { useSyncExternalStore } from 'react'
import { problemStatus } from './problem'
import { retryQueuedChange } from './retry'

export type ChangeQueueConfig<Change, Answer, Data> = {
  /**
   * The mutation key. It is saved with the offline cache, so changing it
   * loses changes still waiting on phones (bump the cache buster then).
   */
  key: QueryKey
  /**
   * Changes in one lane are sent one at a time, in the order they were made.
   * Other mutations may join a lane through its id (plan edits join
   * `shopping`), and are then sent in order with its changes.
   */
  lane: string
  /** Sends one change. Throws what the generated client throws. */
  send: (change: Change) => Promise<Answer>
  /** The data after one change, to show it before the server has it. */
  apply: (data: Data, change: Change) => Data
  /** The cached query the changes apply to. Read again after they're sent. */
  data: QueryKey
  /**
   * The cached data after the server answered a change, until it is read
   * again. Without it, the change is applied with `apply`.
   */
  patch?: (data: Data, change: Change, answer: Answer) => Data
  /** The notice's sentence when the server turned a change down (a 4xx). */
  rejected: (change: Change) => ParseKeys
  /** Clean-up after a change was dropped, once the data has been read again. */
  onDropped?: (queryClient: QueryClient, change: Change) => void
}

export type ChangeQueue<Change, Answer, Data> = {
  readonly config: ChangeQueueConfig<Change, Answer, Data>
  /** Queues a change outside React. Settles when the change has. */
  add(queryClient: QueryClient, change: Change): Promise<void>
  /** True when nothing in the queue's lane is waiting or being sent. */
  isIdle(queryClient: QueryClient): boolean
  /**
   * Takes the waiting changes that `match` out of the queue, unsent. One
   * being sent right now can't be stopped.
   */
  withdraw(queryClient: QueryClient, match: (change: Change) => boolean): void
}

/** A queue of changes. Define each once, at module level. */
export function defineChangeQueue<Change, Answer, Data>(
  config: ChangeQueueConfig<Change, Answer, Data>
): ChangeQueue<Change, Answer, Data> {
  const { key, lane } = config
  return {
    config,
    add(queryClient, change) {
      return new MutationObserver<Answer, Error, Change>(queryClient, {
        mutationKey: key
      })
        .mutate(change)
        .then(
          () => undefined,
          () => undefined
        )
    },
    isIdle(queryClient) {
      return laneLength(queryClient, lane) === 0
    },
    withdraw(queryClient, match) {
      const cache = queryClient.getMutationCache()
      for (const mutation of cache.findAll(pending(key))) {
        if (
          mutation.state.isPaused &&
          match(mutation.state.variables as Change)
        )
          cache.remove(mutation)
      }
    }
  }
}

const pending = (key: QueryKey) =>
  ({
    mutationKey: key,
    status: 'pending'
  }) as const

/** Queues changes from a component. */
export function useAddChange<Change, Answer, Data>(
  queue: ChangeQueue<Change, Answer, Data>
): (change: Change) => void {
  const { mutate } = useMutation<Answer, Error, Change>({
    mutationKey: queue.config.key
  })
  return (change) => mutate(change)
}

/** The queue's changes not yet confirmed by the server, oldest first. */
export function usePendingChanges<Change, Answer, Data>(
  queue: ChangeQueue<Change, Answer, Data>
): Change[] {
  return useMutationState({
    filters: pending(queue.config.key),
    select: (mutation) => mutation.state.variables as Change
  })
}

/** `data` with the queue's changes not yet confirmed applied. */
export function useShown<Change, Answer, Data>(
  queue: ChangeQueue<Change, Answer, Data>,
  data: Data
): Data {
  return usePendingChanges(queue).reduce(queue.config.apply, data)
}

/**
 * Registers the queues' defaults on the query client. Call it before the
 * offline cache is restored: a change saved while offline is sent after a
 * reload, when the component that made it is gone, with these defaults.
 */
export function registerChangeQueues(
  queryClient: QueryClient,
  // biome-ignore lint/suspicious/noExplicitAny: queues of any change type
  queues: ChangeQueue<any, any, any>[]
): void {
  for (const queue of queues) register(queryClient, queue.config)
}

function register<Change, Answer, Data>(
  queryClient: QueryClient,
  config: ChangeQueueConfig<Change, Answer, Data>
): void {
  const { key, lane, send, apply, data, patch, rejected, onDropped } = config
  queryClient.setMutationDefaults(key, {
    mutationFn: send,
    scope: {
      id: lane
    },
    // While the phone is offline the change is paused, not failed (the app's
    // default is to fail, see root-provider.ts).
    networkMode: 'online',
    // A dropped signal is tried again, and so is a 401/403 (a token that
    // expired while offline); any other answer from the server isn't.
    retry: retryQueuedChange,
    onSuccess: (answer: Answer, change: Change) => {
      queryClient.setQueryData<Data>(data, (current) => {
        if (current === undefined) return current
        return patch ? patch(current, change, answer) : apply(current, change)
      })
    },
    onSettled: async (
      _answer: Answer | undefined,
      error: Error | null,
      change: Change
    ) => {
      // Read once the lane is empty (this change is still counted), so 20
      // ticks are one read, or at once when the change was dropped.
      if (error || laneLength(queryClient, lane) <= 1) {
        await queryClient.invalidateQueries({
          queryKey: data
        })
      }
      if (!error) return
      reportDropped(queryClient, error, rejected(change))
      onDropped?.(queryClient, change)
    }
  })
}

/**
 * Tells DroppedChangesNotice that a change was dropped: `rejected` when the
 * server turned it down (a 4xx), otherwise that changes couldn't be saved.
 * For changes outside a queue, such as a plan edit nobody watches any more.
 */
export function reportDropped(
  queryClient: QueryClient,
  error: unknown,
  rejected: ParseKeys
): void {
  noticeOf(queryClient).add(
    isRejection(error) ? rejected : 'common.changesNotSaved'
  )
}

/** A 4xx: the server turned the change down, so sending it again won't help. */
function isRejection(error: unknown): boolean {
  const status = problemStatus(error)
  return status !== undefined && status >= 400 && status < 500
}

/**
 * The mutations in a lane that haven't settled: those waiting and the one
 * being settled, which is still pending while its callbacks run.
 */
function laneLength(queryClient: QueryClient, lane: string): number {
  return queryClient.getMutationCache().findAll({
    predicate: (mutation) =>
      mutation.options.scope?.id === lane && mutation.state.status === 'pending'
  }).length
}

/** The sentences the notice shows, each once, until it is closed. */
class DroppedChanges {
  private sentences: ParseKeys[] = []
  private listeners = new Set<() => void>()

  add(sentence: ParseKeys): void {
    if (this.sentences.includes(sentence)) return
    this.sentences = [
      ...this.sentences,
      sentence
    ]
    this.notify()
  }

  dismiss(): void {
    this.sentences = []
    this.notify()
  }

  read = (): ParseKeys[] => this.sentences

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  private notify(): void {
    for (const listener of this.listeners) listener()
  }
}

const notices = new WeakMap<QueryClient, DroppedChanges>()

function noticeOf(queryClient: QueryClient): DroppedChanges {
  let notice = notices.get(queryClient)
  if (!notice) {
    notice = new DroppedChanges()
    notices.set(queryClient, notice)
  }
  return notice
}

/**
 * What DroppedChangesNotice shows: a sentence for each kind of change that
 * was dropped since the notice was last closed, each once.
 */
export function useDroppedChanges(): {
  sentences: ParseKeys[]
  dismiss: () => void
} {
  const notice = noticeOf(useQueryClient())
  const sentences = useSyncExternalStore(notice.subscribe, notice.read)
  return {
    sentences,
    dismiss: () => notice.dismiss()
  }
}
