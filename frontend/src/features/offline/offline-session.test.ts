// @vitest-environment jsdom
import { onlineManager, QueryClient } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { OFFLINE_CACHE_KEY } from '@/integrations/tanstack-query/persist'
import {
  canStartOffline,
  clearOfflineData,
  hasOfflineData,
  holdRequests,
  readOfflineSession,
  releaseRequests,
  saveOfflineSession,
  syncOfflineSession
} from './offline-session'

const anna = {
  userId: 'user_anna',
  orgId: 'org_home'
}

function withSavedLists(queryClient: QueryClient) {
  localStorage.setItem(OFFLINE_CACHE_KEY, '{}')
  queryClient.setQueryData(
    [
      'shopping-lists'
    ],
    []
  )
}

describe('offline session', () => {
  let queryClient: QueryClient

  beforeEach(() => {
    localStorage.clear()
    queryClient = new QueryClient()
  })

  afterEach(() => {
    releaseRequests()
  })

  it('needs both a signed-in household and saved lists to start offline', () => {
    expect(canStartOffline()).toBe(false)
    saveOfflineSession(anna)
    expect(canStartOffline()).toBe(false)
    localStorage.setItem(OFFLINE_CACHE_KEY, '{}')
    expect(canStartOffline()).toBe(true)
  })

  it('ignores a broken saved session', () => {
    localStorage.setItem('peach.offline-session', '{nope')
    expect(readOfflineSession()).toBeNull()
  })

  it('forgets everything on clear', () => {
    saveOfflineSession(anna)
    withSavedLists(queryClient)
    clearOfflineData(queryClient)
    expect(hasOfflineData()).toBe(false)
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0)
  })

  it('saves the household once signed in to one', () => {
    syncOfflineSession(queryClient, {
      isSignedIn: true,
      ...anna
    })
    expect(readOfflineSession()).toEqual(anna)
  })

  it('waits while the household is being set up', () => {
    syncOfflineSession(queryClient, {
      isSignedIn: true,
      userId: anna.userId,
      orgId: null
    })
    expect(readOfflineSession()).toBeNull()
  })

  it('forgets the saved lists when signed out', () => {
    saveOfflineSession(anna)
    withSavedLists(queryClient)
    syncOfflineSession(queryClient, {
      isSignedIn: false,
      userId: null,
      orgId: null
    })
    expect(hasOfflineData()).toBe(false)
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0)
  })

  it('keeps the lists for the same household', () => {
    saveOfflineSession(anna)
    withSavedLists(queryClient)
    syncOfflineSession(queryClient, {
      isSignedIn: true,
      ...anna
    })
    expect(localStorage.getItem(OFFLINE_CACHE_KEY)).not.toBeNull()
    expect(queryClient.getQueryCache().getAll()).toHaveLength(1)
  })

  it("forgets another household's lists", () => {
    saveOfflineSession(anna)
    withSavedLists(queryClient)
    const other = {
      userId: anna.userId,
      orgId: 'org_other'
    }
    syncOfflineSession(queryClient, {
      isSignedIn: true,
      ...other
    })
    expect(localStorage.getItem(OFFLINE_CACHE_KEY)).toBeNull()
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0)
    expect(readOfflineSession()).toEqual(other)
  })

  it('holds requests until released, whatever the window says', () => {
    holdRequests()
    expect(onlineManager.isOnline()).toBe(false)
    window.dispatchEvent(new Event('online'))
    expect(onlineManager.isOnline()).toBe(false)
    releaseRequests()
    expect(onlineManager.isOnline()).toBe(navigator.onLine)
    window.dispatchEvent(new Event('offline'))
    expect(onlineManager.isOnline()).toBe(false)
    window.dispatchEvent(new Event('online'))
    expect(onlineManager.isOnline()).toBe(true)
  })
})
