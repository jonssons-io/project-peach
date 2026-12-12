import { describe, expect, it } from 'vitest'
import {
  chooseHousehold,
  leavingAllBut,
  type Membership
} from './household-choice'

const solo: Membership = {
  id: 'org_solo',
  name: 'Mitt hushåll',
  membersCount: 1,
  joinedAt: new Date('2026-12-01')
}
const shared: Membership = {
  id: 'org_shared',
  name: 'Vårt hushåll',
  membersCount: 2,
  joinedAt: new Date('2026-12-12')
}
const otherShared: Membership = {
  id: 'org_other',
  name: 'Kollektivet',
  membersCount: 3,
  joinedAt: new Date('2026-11-01')
}

describe('chooseHousehold: the active household', () => {
  it('is ready when the only household is active', () => {
    expect(
      chooseHousehold({
        activeId: 'org_solo',
        memberships: [
          solo
        ]
      })
    ).toEqual({
      kind: 'ready'
    })
  })

  it('creates a household when there is none', () => {
    expect(
      chooseHousehold({
        activeId: null,
        memberships: []
      })
    ).toEqual({
      kind: 'create'
    })
  })

  it('trusts an active household Clerk has not listed yet', () => {
    expect(
      chooseHousehold({
        activeId: 'org_new',
        memberships: []
      })
    ).toEqual({
      kind: 'ready'
    })
  })

  it('activates the only household when none is active', () => {
    expect(
      chooseHousehold({
        activeId: null,
        memberships: [
          shared
        ]
      })
    ).toMatchObject({
      kind: 'activate',
      household: {
        id: 'org_shared'
      }
    })
  })

  it('picks the shared household, not memberships[0]', () => {
    expect(
      chooseHousehold({
        activeId: null,
        memberships: [
          solo,
          shared
        ],
        askLater: true
      })
    ).toMatchObject({
      kind: 'activate',
      household: {
        id: 'org_shared'
      }
    })
  })

  it('keeps the active one after "ask later"', () => {
    expect(
      chooseHousehold({
        activeId: 'org_solo',
        memberships: [
          solo,
          shared
        ],
        askLater: true
      })
    ).toEqual({
      kind: 'ready'
    })
  })
})

describe('chooseHousehold: which households are removed', () => {
  it('asks when in a shared household and others, keeping the newest shared one', () => {
    expect(
      chooseHousehold({
        activeId: 'org_solo',
        memberships: [
          solo,
          otherShared,
          shared
        ]
      })
    ).toEqual({
      kind: 'joined',
      household: {
        id: 'org_shared',
        name: 'Vårt hushåll'
      },
      leaving: {
        deleted: [
          {
            id: 'org_solo',
            name: 'Mitt hushåll'
          }
        ],
        left: [
          {
            id: 'org_other',
            name: 'Kollektivet'
          }
        ]
      }
    })
  })

  it('never removes anything when the user is in one household', () => {
    expect(
      chooseHousehold({
        activeId: 'org_shared',
        memberships: [
          shared
        ]
      })
    ).toEqual({
      kind: 'ready'
    })
  })

  it('removes nothing when no household is shared', () => {
    expect(
      chooseHousehold({
        activeId: 'org_solo',
        memberships: [
          solo,
          {
            ...solo,
            id: 'org_solo_2'
          }
        ]
      })
    ).toEqual({
      kind: 'ready'
    })
  })
})

describe('leavingAllBut', () => {
  it('deletes households the user is alone in and leaves the others', () => {
    expect(
      leavingAllBut(
        [
          solo,
          otherShared
        ],
        'org_joined'
      )
    ).toEqual({
      deleted: [
        {
          id: 'org_solo',
          name: 'Mitt hushåll'
        }
      ],
      left: [
        {
          id: 'org_other',
          name: 'Kollektivet'
        }
      ]
    })
  })

  it('removes nothing for someone with no household yet', () => {
    expect(leavingAllBut([], 'org_joined')).toEqual({
      deleted: [],
      left: []
    })
  })
})
