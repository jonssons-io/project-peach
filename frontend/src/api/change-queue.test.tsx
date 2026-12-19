// @vitest-environment jsdom
import {
  dehydrate,
  hydrate,
  onlineManager,
  QueryClient,
  QueryClientProvider,
  QueryObserver
} from '@tanstack/react-query'
import {
  act,
  cleanup,
  render,
  renderHook,
  screen,
  waitFor
} from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import { tk } from '@/test/tk'
import {
  defineChangeQueue,
  registerChangeQueues,
  useAddChange,
  usePendingChanges,
  useShown
} from './change-queue'
import { DroppedChangesNotice } from './DroppedChangesNotice'

// A queue of notes, sent through the generated client to a fake server
// behind the fetch seam. What it does is what every queue does.
type Note = {
  id: string
  text: string
}
type NoteChange =
  | {
      type: 'save'
      note: Note
    }
  | {
      type: 'delete'
      id: string
    }

async function sendNote(change: NoteChange): Promise<Note | undefined> {
  if (change.type === 'delete') {
    await client.delete({
      url: `/notes/${change.id}`,
      throwOnError: true
    })
    return undefined
  }
  const { data } = await client.put<
    {
      200: Note
    },
    unknown,
    true
  >({
    url: `/notes/${change.note.id}`,
    body: change.note,
    headers: {
      'Content-Type': 'application/json'
    },
    throwOnError: true
  })
  return data
}

function applyNote(notes: Note[], change: NoteChange): Note[] {
  if (change.type === 'delete')
    return notes.filter((note) => note.id !== change.id)
  return [
    ...notes.filter((note) => note.id !== change.note.id),
    change.note
  ]
}

const NOTES = [
  'notes'
]
const dropped = vi.fn()

const notes = defineChangeQueue<NoteChange, Note | undefined, Note[]>({
  key: [
    'notes',
    'change'
  ],
  lane: 'notes',
  send: sendNote,
  apply: applyNote,
  data: NOTES,
  rejected: () => 'shopping.usual.changeDropped',
  onDropped: (queryClient, change) =>
    dropped(change, queryClient.getQueryData(NOTES))
})

// A second queue in the same lane, as plan edits join the shopping lane.
const tags = defineChangeQueue<string, unknown, string[]>({
  key: [
    'tags',
    'change'
  ],
  lane: 'notes',
  send: async (tag) =>
    (
      await client.post({
        url: `/tags/${tag}`,
        throwOnError: true
      })
    ).data,
  apply: (all, tag) => [
    ...all,
    tag
  ],
  data: [
    'tags'
  ],
  rejected: () => 'shopping.page.changesDropped'
})

const note = (id: string, text = id): Note => ({
  id,
  text
})

const problem = (status: number) =>
  Response.json(
    {
      status,
      title: 'Problem'
    },
    {
      status
    }
  )

/**
 * A query client like the app's, with the queues registered, a fake server
 * that answers `answer`, and the notes kept in the cache by an observer.
 */
function setup(answer: (request: Request) => Response | Promise<Response>) {
  const sent: string[] = []
  let reads = 0
  let server: Note[] = []
  client.setConfig({
    baseUrl: 'https://api.test',
    fetch: vi.fn<typeof fetch>(async (input) => {
      const request = input as Request
      const { pathname } = new URL(request.url)
      if (request.method === 'GET') {
        reads += 1
        return Response.json(server)
      }
      sent.push(`${request.method} ${pathname}`)
      return answer(request)
    })
  })
  const queryClient = new QueryClient()
  // As the provider does: resumes paused changes when back online.
  queryClient.mount()
  registerChangeQueues(queryClient, [
    notes,
    tags
  ])
  queryClient.setQueryData(NOTES, [])
  new QueryObserver(queryClient, {
    queryKey: NOTES,
    queryFn: async () =>
      (
        await client.get<
          {
            200: Note[]
          },
          unknown,
          true
        >({
          url: '/notes',
          throwOnError: true
        })
      ).data,
    staleTime: Number.POSITIVE_INFINITY
  }).subscribe(() => undefined)
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  return {
    sent,
    queryClient,
    wrapper,
    reads: () => reads,
    setServer: (notes: Note[]) => {
      server = notes
    }
  }
}

/** Answers a change with what was sent, as a save does. */
const saved = async (request: Request) =>
  Response.json(request.body ? await request.json() : {})

afterEach(() => {
  cleanup()
  onlineManager.setOnline(true)
  dropped.mockReset()
})

describe('a change queue', () => {
  it('keeps changes on the phone while offline and sends them in order, lane by lane', async () => {
    const { sent, queryClient } = setup(saved)
    onlineManager.setOnline(false)

    const done = [
      notes.add(queryClient, {
        type: 'save',
        note: note('a')
      }),
      tags.add(queryClient, 'x'),
      notes.add(queryClient, {
        type: 'delete',
        id: 'b'
      })
    ]
    await waitFor(() => expect(notes.isIdle(queryClient)).toBe(false))
    expect(sent).toEqual([])

    onlineManager.setOnline(true)
    await Promise.all(done)
    expect(sent).toEqual([
      'PUT /notes/a',
      'POST /tags/x',
      'DELETE /notes/b'
    ])
    expect(notes.isIdle(queryClient)).toBe(true)
    queryClient.unmount()
  })

  it('sends changes saved before a reload once the queues are registered again', async () => {
    const before = setup(saved)
    onlineManager.setOnline(false)
    void notes.add(before.queryClient, {
      type: 'save',
      note: note('a')
    })
    await waitFor(() => expect(notes.isIdle(before.queryClient)).toBe(false))
    const cache = dehydrate(before.queryClient)
    before.queryClient.unmount()

    // The app starts again: the queues are registered, then the cache restored.
    const after = setup(saved)
    hydrate(after.queryClient, cache)
    onlineManager.setOnline(true)
    await after.queryClient.resumePausedMutations()

    await waitFor(() =>
      expect(after.sent).toEqual([
        'PUT /notes/a'
      ])
    )
    after.queryClient.unmount()
  })

  it('shows waiting changes on top of the data until the server has them', async () => {
    const { queryClient, wrapper, setServer } = setup(saved)
    onlineManager.setOnline(false)
    const { result } = renderHook(
      () => ({
        add: useAddChange(notes),
        pending: usePendingChanges(notes),
        shown: useShown(notes, [
          note('a', 'old')
        ])
      }),
      {
        wrapper
      }
    )

    act(() =>
      result.current.add({
        type: 'save',
        note: note('a', 'new')
      })
    )
    await waitFor(() =>
      expect(result.current.shown).toEqual([
        note('a', 'new')
      ])
    )
    expect(result.current.pending).toHaveLength(1)

    setServer([
      note('a', 'new')
    ])
    onlineManager.setOnline(true)
    await waitFor(() => expect(result.current.pending).toEqual([]))
    expect(queryClient.getQueryData(NOTES)).toEqual([
      note('a', 'new')
    ])
    queryClient.unmount()
  })

  it('keeps sent changes in the data and reads it once the lane is empty', async () => {
    let release = () => {}
    const { sent, queryClient, reads } = setup(async (request) => {
      // The second change is held, to look at the data while it is sent.
      if (request.url.endsWith('/b')) {
        await new Promise<void>((resolve) => {
          release = resolve
        })
      }
      return saved(request)
    })
    const done = [
      notes.add(queryClient, {
        type: 'save',
        note: note('a')
      }),
      notes.add(queryClient, {
        type: 'save',
        note: note('b')
      })
    ]
    await done[0]
    await waitFor(() => expect(sent).toContain('PUT /notes/b'))
    expect(queryClient.getQueryData(NOTES)).toEqual([
      note('a')
    ])
    expect(reads()).toBe(0)

    release()
    await done[1]
    expect(reads()).toBe(1)
    queryClient.unmount()
  })

  it('drops a change the server turns down, reads the data at once and says so once', async () => {
    const { queryClient, wrapper, reads, setServer } = setup(() => problem(409))
    setServer([
      note('theirs')
    ])
    render(<DroppedChangesNotice />, {
      wrapper
    })

    await Promise.all([
      notes.add(queryClient, {
        type: 'save',
        note: note('a')
      }),
      notes.add(queryClient, {
        type: 'save',
        note: note('b')
      })
    ])

    expect(reads()).toBe(2)
    // The clean-up runs on the data as read again.
    expect(dropped).toHaveBeenLastCalledWith(
      {
        type: 'save',
        note: note('b')
      },
      [
        note('theirs')
      ]
    )
    const notice = await screen.findByRole('status')
    expect(notice.textContent).toBe(
      `${tk('shopping.usual.changeDropped')}${tk('common.close')}`
    )

    act(() =>
      screen
        .getByRole('button', {
          name: tk('common.close')
        })
        .click()
    )
    expect(screen.queryByRole('status')).toBeNull()
    queryClient.unmount()
  })

  it('drops a change the server fails on and says it could not be saved', async () => {
    const { queryClient, wrapper } = setup(() => problem(500))
    render(<DroppedChangesNotice />, {
      wrapper
    })

    await notes.add(queryClient, {
      type: 'save',
      note: note('a')
    })
    await tags.add(queryClient, 'x')

    // One sentence for each kind of drop, each once.
    expect((await screen.findByRole('status')).textContent).toBe(
      `${tk('common.changesNotSaved')}${tk('common.close')}`
    )
    queryClient.unmount()
  })

  it('tries a change again after a 401, such as a token that expired offline', async () => {
    let answered = 0
    const { sent, queryClient, wrapper } = setup(async (request) => {
      answered += 1
      return answered === 1 ? problem(401) : saved(request)
    })
    render(<DroppedChangesNotice />, {
      wrapper
    })

    await notes.add(queryClient, {
      type: 'save',
      note: note('a')
    })

    expect(sent).toEqual([
      'PUT /notes/a',
      'PUT /notes/a'
    ])
    expect(dropped).not.toHaveBeenCalled()
    expect(screen.queryByRole('status')).toBeNull()
    queryClient.unmount()
  }, 5_000)

  it('takes waiting changes out of the queue, unsent', async () => {
    const { sent, queryClient } = setup(saved)
    onlineManager.setOnline(false)
    const done = [
      notes.add(queryClient, {
        type: 'save',
        note: note('a')
      }),
      notes.add(queryClient, {
        type: 'save',
        note: note('b')
      })
    ]
    await waitFor(() => expect(notes.isIdle(queryClient)).toBe(false))

    notes.withdraw(
      queryClient,
      (change) => change.type === 'save' && change.note.id === 'a'
    )
    onlineManager.setOnline(true)
    await done[1]

    expect(sent).toEqual([
      'PUT /notes/b'
    ])
    queryClient.unmount()
  })
})
