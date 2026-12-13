import { useOrganization, useUser } from '@clerk/react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckIcon, CopyIcon, Share2Icon, Trash2Icon } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { Avatar } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { t } from '@/lib/i18n'
import {
  createJoinLink,
  deleteJoinLink,
  joinLinkQueryOptions,
  joinUrl,
  madeJoinLinkKey,
  type NewJoinLink
} from './join-links-api'

type MembersDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/**
 * Lists the household's members and holds its join link. Opened from the
 * profile menu.
 */
export function MembersDrawer({ open, onOpenChange }: MembersDrawerProps) {
  const { t } = useTranslation()
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title={t('household.members.title')}
      description={t('household.members.description')}
    >
      {open ? <MembersPanel /> : null}
    </DrawerShell>
  )
}

export function MembersPanel() {
  const { t } = useTranslation()
  const { user } = useUser()
  const { isLoaded, organization, memberships } = useOrganization({
    memberships: {
      pageSize: 20
    }
  })

  if (!isLoaded || !organization) {
    return (
      <p className="p-4 text-muted-foreground text-sm">{t('common.loading')}</p>
    )
  }

  return (
    <>
      <ul
        className="grid flex-1 content-start gap-3 overflow-y-auto p-4"
        aria-label={t('household.members.title')}
      >
        {memberships?.data?.map((membership) => {
          const person = membership.publicUserData
          const name =
            [
              person?.firstName,
              person?.lastName
            ]
              .filter(Boolean)
              .join(' ') ||
            person?.identifier ||
            t('household.members.unknownName')
          const isYou = person?.userId === user?.id
          return (
            <MemberRow
              key={membership.id}
              name={
                isYou
                  ? t('household.members.you', {
                      name
                    })
                  : name
              }
              detail={person?.identifier}
              imageUrl={person?.imageUrl}
            />
          )
        })}
      </ul>
      <JoinLinkPanel />
    </>
  )
}

type MemberRowProps = {
  name: string
  detail?: string
  imageUrl?: string
}

function MemberRow({ name, detail, imageUrl }: MemberRowProps) {
  return (
    <li className="flex items-center gap-3">
      <Avatar
        src={imageUrl}
        name={name}
      />
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium text-sm">{name}</p>
        {detail ? (
          <p className="truncate text-muted-foreground text-xs">{detail}</p>
        ) : null}
      </div>
    </li>
  )
}

/** How long the copy button shows its check mark. */
const COPIED_MS = 2500

/** "19 december", in Swedish. */
function expiresDate(expiresAt: string): string {
  return new Date(expiresAt).toLocaleDateString('sv-SE', {
    day: 'numeric',
    month: 'long'
  })
}

/** "Gäller till 19 december. Kan användas en gång." */
export function expiresText(expiresAt: string): string {
  return t('household.joinLink.expires', {
    date: expiresDate(expiresAt)
  })
}

/**
 * The household's join link (#148): made by the backend, shared however you
 * like. Works for 7 days and once; a new link replaces the old one.
 */
export function JoinLinkPanel() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const link = useQuery(joinLinkQueryOptions())
  // The server sends the token only when the link is made, so the panel
  // keeps it from that answer. A refetch never overwrites it.
  const made = useQuery({
    queryKey: madeJoinLinkKey,
    queryFn: () =>
      queryClient.getQueryData<NewJoinLink | null>(madeJoinLinkKey) ?? null,
    staleTime: Number.POSITIVE_INFINITY
  })
  const [copied, setCopied] = useState(false)

  // The check mark turns back into the copy icon after a moment.
  useEffect(() => {
    if (!copied) return
    const timer = setTimeout(() => setCopied(false), COPIED_MS)
    return () => clearTimeout(timer)
  }, [
    copied
  ])

  const setLink = (value: NewJoinLink | null) => {
    setCopied(false)
    queryClient.setQueryData(madeJoinLinkKey, value)
    queryClient.setQueryData(
      joinLinkQueryOptions().queryKey,
      value
        ? {
            expiresAt: value.expiresAt
          }
        : null
    )
  }
  const create = useMutation({
    mutationFn: createJoinLink,
    onSuccess: setLink
  })
  const remove = useMutation({
    mutationFn: deleteJoinLink,
    onSuccess: () => setLink(null)
  })
  const busy = create.isPending || remove.isPending
  const failed = create.isError || remove.isError || link.isError

  // The link made here is shown only while it's still the household's link:
  // the other member may have made a new one, or it may have been used.
  const shown =
    link.data && made.data && made.data.expiresAt === link.data.expiresAt
      ? made.data
      : null
  const url = shown ? joinUrl(shown.token) : null
  const canShare = typeof navigator !== 'undefined' && 'share' in navigator

  return (
    <section
      aria-labelledby="join-link-heading"
      className="grid shrink-0 gap-3 border-t p-4"
    >
      <div className="grid gap-1">
        <h3
          id="join-link-heading"
          className="font-medium text-sm"
        >
          {t('household.joinLink.heading')}
        </h3>
        <p className="text-muted-foreground text-xs">
          {t('household.joinLink.description')}
        </p>
      </div>
      {link.isPending ? (
        <p className="text-muted-foreground text-sm">{t('common.loading')}</p>
      ) : url && shown ? (
        <>
          {/*
            Phones: the link, its expiry, then "Skapa ny länk" with the icon
            buttons on one row. Wider: the icon buttons sit beside the link.
          */}
          <div className="grid items-center gap-x-2 gap-y-1 sm:grid-cols-[1fr_auto]">
            <Input
              readOnly
              value={url}
              aria-label={t('household.joinLink.urlLabel')}
              className="sm:col-start-1 sm:row-start-1"
              onFocus={(event) => event.currentTarget.select()}
            />
            <p className="text-muted-foreground text-xs sm:col-start-1 sm:row-start-2">
              {expiresText(shown.expiresAt)}
            </p>
            <div className="mt-2 flex items-center justify-between gap-2 sm:contents">
              <Button
                variant="outline"
                className="sm:col-span-2 sm:row-start-3 sm:mt-2 sm:justify-self-end"
                disabled={busy}
                onClick={() => create.mutate()}
              >
                {create.isPending
                  ? t('common.creating')
                  : t('household.joinLink.createNew')}
              </Button>
              <div className="flex items-center gap-1 sm:col-start-2 sm:row-start-1">
                {canShare ? (
                  <Button
                    variant="ghost"
                    size="icon"
                    className="sm:hidden"
                    aria-label={t('household.joinLink.share')}
                    title={t('household.joinLink.share')}
                    onClick={() =>
                      navigator
                        .share({
                          title: t('household.joinLink.shareTitle'),
                          url
                        })
                        .catch(() => {
                          // Closed the share sheet.
                        })
                    }
                  >
                    <Share2Icon />
                  </Button>
                ) : null}
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={t('household.joinLink.copy')}
                  title={t('household.joinLink.copy')}
                  onClick={() =>
                    navigator.clipboard
                      .writeText(url)
                      .then(() => setCopied(true))
                      .catch(() => setCopied(false))
                  }
                >
                  {copied ? <CheckIcon /> : <CopyIcon />}
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={t('household.joinLink.remove')}
                  title={t('household.joinLink.remove')}
                  disabled={busy}
                  onClick={() => remove.mutate()}
                >
                  <Trash2Icon />
                </Button>
              </div>
            </div>
          </div>
          {/* Told to screen readers only, so nothing below moves. */}
          <span
            role="status"
            className="sr-only"
          >
            {copied ? t('household.joinLink.copied') : ''}
          </span>
        </>
      ) : link.data ? (
        <div className="grid gap-3">
          <div className="grid gap-1">
            <p className="text-sm">
              {t('household.joinLink.exists', {
                date: expiresDate(link.data.expiresAt)
              })}
            </p>
            <p className="text-muted-foreground text-xs">
              {t('household.joinLink.shownOnce')}
            </p>
          </div>
          <div className="flex justify-end gap-2">
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => remove.mutate()}
            >
              {remove.isPending
                ? t('household.joinLink.removing')
                : t('household.joinLink.remove')}
            </Button>
            <Button
              disabled={busy}
              onClick={() => create.mutate()}
            >
              {create.isPending
                ? t('common.creating')
                : t('household.joinLink.createNew')}
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex justify-end">
          <Button
            disabled={busy}
            onClick={() => create.mutate()}
          >
            {create.isPending
              ? t('common.creating')
              : t('household.joinLink.create')}
          </Button>
        </div>
      )}
      {failed ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          {t('app.somethingWentWrong')}
        </p>
      ) : null}
    </section>
  )
}
