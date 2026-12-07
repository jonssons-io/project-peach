import { useOrganization, useUser } from '@clerk/react'
import { isClerkAPIResponseError } from '@clerk/react/errors'
import { useMutation } from '@tanstack/react-query'
import { type FormEvent, type ReactNode, useId, useState } from 'react'
import { Avatar } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'

/**
 * Both members get the admin role, so they have equal rights in the
 * household (#40 relies on this).
 */
export const MEMBER_ROLE = 'org:admin'

function errorMessage(error: unknown) {
  if (isClerkAPIResponseError(error)) {
    const first = error.errors[0]
    return first?.longMessage ?? first?.message ?? 'Något gick fel.'
  }
  return 'Något gick fel. Försök igen.'
}

type MembersDialogProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/** Lists the household's members and pending invites, and sends new invites. */
export function MembersDialog({ open, onOpenChange }: MembersDialogProps) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Medlemmar</DialogTitle>
          <DialogDescription>
            Alla i hushållet ser samma planering och har samma behörighet.
          </DialogDescription>
        </DialogHeader>
        {open ? <MembersPanel /> : null}
      </DialogContent>
    </Dialog>
  )
}

export function MembersPanel() {
  const { user } = useUser()
  const { isLoaded, organization, memberships, invitations } = useOrganization({
    memberships: {
      pageSize: 20
    },
    invitations: {
      pageSize: 20,
      status: [
        'pending'
      ]
    }
  })

  if (!isLoaded || !organization) {
    return <p className="text-muted-foreground text-sm">Laddar…</p>
  }

  return (
    <div className="grid gap-6">
      <ul
        className="grid gap-3"
        aria-label="Medlemmar"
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
            'Okänd'
          const isYou = person?.userId === user?.id
          return (
            <MemberRow
              key={membership.id}
              name={isYou ? `${name} (du)` : name}
              detail={person?.identifier}
              imageUrl={person?.imageUrl}
              status="Medlem"
            />
          )
        })}
        {invitations?.data?.map((invitation) => (
          <MemberRow
            key={invitation.id}
            name={invitation.emailAddress}
            status="Inbjuden"
            action={
              <RevokeButton
                onRevoke={async () => {
                  await invitation.revoke()
                  await invitations.revalidate?.()
                }}
              />
            }
          />
        ))}
      </ul>
      <InviteForm
        onInvite={async (emailAddress) => {
          await organization.inviteMember({
            emailAddress,
            role: MEMBER_ROLE
          })
          await invitations?.revalidate?.()
        }}
      />
    </div>
  )
}

type MemberRowProps = {
  name: string
  detail?: string
  imageUrl?: string
  status: string
  action?: ReactNode
}

function MemberRow({ name, detail, imageUrl, status, action }: MemberRowProps) {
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
      <span className="text-muted-foreground text-xs">{status}</span>
      {action}
    </li>
  )
}

function RevokeButton({ onRevoke }: { onRevoke: () => Promise<void> }) {
  const revoke = useMutation({
    mutationFn: () => onRevoke()
  })
  return (
    <Button
      variant="ghost"
      size="sm"
      disabled={revoke.isPending}
      onClick={() => revoke.mutate()}
    >
      Återkalla
    </Button>
  )
}

type InviteFormProps = {
  onInvite: (emailAddress: string) => Promise<void>
}

export function InviteForm({ onInvite }: InviteFormProps) {
  const inputId = useId()
  const [email, setEmail] = useState('')
  const invite = useMutation({
    mutationFn: (emailAddress: string) => onInvite(emailAddress),
    onSuccess: () => setEmail('')
  })

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const emailAddress = email.trim()
    if (emailAddress) invite.mutate(emailAddress)
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="grid gap-2"
    >
      <label
        htmlFor={inputId}
        className="font-medium text-sm"
      >
        Bjud in med e-post
      </label>
      <div className="flex gap-2">
        <Input
          id={inputId}
          type="email"
          required
          autoComplete="email"
          placeholder="namn@exempel.se"
          value={email}
          onChange={(event) => {
            setEmail(event.target.value)
            if (invite.isError || invite.isSuccess) invite.reset()
          }}
          aria-invalid={invite.isError || undefined}
        />
        <Button
          type="submit"
          disabled={invite.isPending}
        >
          {invite.isPending ? 'Skickar…' : 'Skicka inbjudan'}
        </Button>
      </div>
      {invite.isError ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          {errorMessage(invite.error)}
        </p>
      ) : null}
      {invite.isSuccess ? (
        <p
          role="status"
          className="text-muted-foreground text-sm"
        >
          Inbjudan skickad till {invite.variables}.
        </p>
      ) : null}
    </form>
  )
}
