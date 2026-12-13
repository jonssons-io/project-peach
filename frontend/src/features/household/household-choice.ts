/**
 * Which household the signed-in user should be in, decided from their Clerk
 * memberships (#148). Pure, so it can be tested without Clerk.
 *
 * Rules (decided 12 December 2026, on #148 and in AFFiNE Decisions):
 * - A household is shared when it has another member. The shared one is made
 *   active, not `memberships[0]`.
 * - Joining another household is always confirmed first, because a
 *   household the user is alone in is deleted (its data with it, through the
 *   backend's Clerk webhook, #147). Nothing is merged.
 * - A household that has other members is kept; the user only leaves it.
 */

export type HouseholdRef = {
  id: string
  name: string
}

export type Membership = HouseholdRef & {
  /** How many members the household has, the user included. */
  membersCount: number
  /** When the user became a member. */
  joinedAt: Date
}

/** What happens to the user's other households when they join one. */
export type Leaving = {
  /** Households the user is alone in: deleted. */
  deleted: HouseholdRef[]
  /** Households with other members: the user leaves, the others keep them. */
  left: HouseholdRef[]
}

export type HouseholdChoice =
  /** The active household is the right one. */
  | {
      kind: 'ready'
    }
  /** No household at all: create one (first sign-in). */
  | {
      kind: 'create'
    }
  /** Make this household active. Nothing is deleted. */
  | {
      kind: 'activate'
      household: HouseholdRef
    }
  /**
   * A member of a shared household and of others, e.g. when the app closed
   * halfway through joining. Ask before leaving the others.
   */
  | {
      kind: 'joined'
      household: HouseholdRef
      leaving: Leaving
    }

/** What joining `keepId` does to the user's other households. */
export function leavingAllBut(
  memberships: Membership[],
  keepId: string
): Leaving {
  const others = memberships.filter((m) => m.id !== keepId)
  const ref = ({ id, name }: Membership): HouseholdRef => ({
    id,
    name
  })
  return {
    deleted: others.filter((m) => m.membersCount <= 1).map(ref),
    left: others.filter((m) => m.membersCount > 1).map(ref)
  }
}

const newestFirst = (a: Membership, b: Membership) =>
  b.joinedAt.getTime() - a.joinedAt.getTime()

/**
 * Decides what to do. `askLater` is set when the user closed the question
 * without answering: it isn't asked again until the app starts again, and
 * nothing is deleted.
 */
export function chooseHousehold({
  activeId,
  memberships,
  askLater = false
}: {
  activeId: string | null | undefined
  memberships: Membership[]
  askLater?: boolean
}): HouseholdChoice {
  // The newest shared household is the one joined last.
  const joined = memberships
    .filter((m) => m.membersCount > 1)
    .sort(newestFirst)[0]

  if (joined && memberships.length > 1 && !askLater) {
    return {
      kind: 'joined',
      household: {
        id: joined.id,
        name: joined.name
      },
      leaving: leavingAllBut(memberships, joined.id)
    }
  }

  if (memberships.length === 0) {
    // An active household Clerk hasn't listed yet is trusted, never doubled.
    return activeId
      ? {
          kind: 'ready'
        }
      : {
          kind: 'create'
        }
  }
  if (activeId && memberships.some((m) => m.id === activeId)) {
    return {
      kind: 'ready'
    }
  }
  // A shared household wins. Otherwise (several households, none shared)
  // the newest. Nothing is deleted without asking.
  const pick =
    joined ??
    [
      ...memberships
    ].sort(newestFirst)[0]
  return {
    kind: 'activate',
    household: {
      id: pick.id,
      name: pick.name
    }
  }
}
