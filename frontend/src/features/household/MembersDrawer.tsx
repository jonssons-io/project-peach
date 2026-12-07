import { useOrganization, useUser } from '@clerk/react'
import { isClerkAPIResponseError } from '@clerk/react/errors'
import { useForm } from '@tanstack/react-form'
import { useMutation } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { TextField } from '@/components/form/TextField'
import { Avatar } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'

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

type MembersDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/**
 * Lists the household's members and pending invites, and sends new invites.
 * Opened from the profile menu.
 */
export function MembersDrawer({ open, onOpenChange }: MembersDrawerProps) {
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title="Medlemmar"
      description="Alla i hushållet ser samma planering och har samma behörighet."
    >
      {open ? <MembersPanel /> : null}
    </DrawerShell>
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
    return <p className="p-4 text-muted-foreground text-sm">Laddar…</p>
  }

  return (
    <>
      <ul
        className="grid flex-1 content-start gap-3 overflow-y-auto p-4"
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
    </>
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

/** An error message if `text` isn't an email address. */
export function emailError(text: string): string | undefined {
  const trimmed = text.trim()
  if (trimmed === '') return 'Fyll i en e-postadress.'
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmed)) {
    return 'Ange en hel e-postadress, t.ex. namn@exempel.se.'
  }
  return undefined
}

type InviteFormProps = {
  onInvite: (emailAddress: string) => Promise<void>
}

/** Sends an invite by email. Sits in the drawer's footer. */
export function InviteForm({ onInvite }: InviteFormProps) {
  const invite = useMutation({
    mutationFn: (emailAddress: string) => onInvite(emailAddress)
  })
  const form = useForm({
    defaultValues: {
      email: ''
    },
    onSubmit: async ({ value, formApi }) => {
      await invite.mutateAsync(value.email.trim())
      formApi.reset()
    }
  })

  return (
    <form
      noValidate
      className="grid shrink-0 gap-3 border-t p-4"
      onSubmit={(event) => {
        event.preventDefault()
        void form.handleSubmit().catch(() => {
          // The mutation shows the error.
        })
      }}
    >
      <form.Field
        name="email"
        validators={{
          onBlur: ({ value }) => (value.trim() ? emailError(value) : undefined),
          onSubmit: ({ value }) => emailError(value)
        }}
        listeners={{
          onChange: () => {
            // A new address hides the last send's result.
            if (invite.isError || invite.isSuccess) invite.reset()
          }
        }}
      >
        {(field) => (
          <TextField
            field={field}
            label="Bjud in med e-post"
            required
            type="email"
            autoComplete="email"
            placeholder="namn@exempel.se"
            assistiveText="Hen får ett mejl med en länk för att gå med i hushållet."
          />
        )}
      </form.Field>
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
      <form.Subscribe selector={(state) => state.isSubmitting}>
        {(isSubmitting) => (
          <div className="flex justify-end">
            <Button
              type="submit"
              disabled={isSubmitting}
            >
              {isSubmitting ? 'Skickar…' : 'Skicka inbjudan'}
            </Button>
          </div>
        )}
      </form.Subscribe>
    </form>
  )
}
