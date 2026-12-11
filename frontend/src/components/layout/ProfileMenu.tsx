import { useClerk, useUser } from '@clerk/react'
import { useQueryClient } from '@tanstack/react-query'
import { useNavigate, useSearch } from '@tanstack/react-router'
import {
  ActivityIcon,
  LogOutIcon,
  SettingsIcon,
  SunMoonIcon,
  UsersIcon
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { Avatar } from '@/components/ui/avatar'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger
} from '@/components/ui/dropdown-menu'
import { MembersDrawer } from '@/features/household/MembersDrawer'
import { clearOfflineData } from '@/features/offline/offline-session'
import { SettingsDrawer } from '@/features/settings/SettingsDrawer'
import { type ThemePreference, useTheme } from '@/features/theme/theme'

const THEME_OPTIONS: {
  value: ThemePreference
  label: string
}[] = [
  {
    value: 'light',
    label: 'Ljust'
  },
  {
    value: 'dark',
    label: 'Mörkt'
  },
  {
    value: 'system',
    label: 'Som systemet'
  }
]

function isThemePreference(value: string): value is ThemePreference {
  return THEME_OPTIONS.some((option) => option.value === value)
}

/** The signed-in user's picture, opening a menu with members, settings, theme and sign-out. */
export function ProfileMenu() {
  const { user } = useUser()
  const { signOut } = useClerk()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { theme, setTheme } = useTheme()
  const [membersOpen, setMembersOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const { settings: settingsParam } = useSearch({
    from: '/_authenticated'
  })

  // ?settings=open (Google's way back after granting calendar access) opens
  // the settings, then leaves the address as it was.
  useEffect(() => {
    if (settingsParam !== 'open') return
    setSettingsOpen(true)
    void navigate({
      to: '.',
      search: (prev) => ({
        ...prev,
        settings: undefined
      }),
      replace: true
    })
  }, [
    settingsParam,
    navigate
  ])

  if (!user) return null

  const name =
    user.fullName ?? user.primaryEmailAddress?.emailAddress ?? 'Profil'

  const handleSignOut = async () => {
    await signOut({
      redirectUrl: '/sign-in'
    })
    // Nothing household-specific stays on the phone (#106).
    clearOfflineData(queryClient)
  }

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger
          className="cursor-pointer rounded-full outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          aria-label="Öppna profilmenyn"
        >
          <Avatar
            src={user.imageUrl}
            name={name}
          />
        </DropdownMenuTrigger>
        <DropdownMenuContent
          align="end"
          className="w-56"
        >
          <DropdownMenuLabel>
            <p className="truncate">{name}</p>
            <p className="truncate font-normal text-muted-foreground text-xs">
              {user.primaryEmailAddress?.emailAddress}
            </p>
          </DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => setMembersOpen(true)}>
            <UsersIcon />
            Medlemmar
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => setSettingsOpen(true)}>
            <SettingsIcon />
            Inställningar
          </DropdownMenuItem>
          <DropdownMenuSub>
            <DropdownMenuSubTrigger>
              <SunMoonIcon />
              Utseende
            </DropdownMenuSubTrigger>
            <DropdownMenuSubContent>
              <DropdownMenuRadioGroup
                value={theme}
                onValueChange={(value) => {
                  if (isThemePreference(value)) setTheme(value)
                }}
              >
                {THEME_OPTIONS.map((option) => (
                  <DropdownMenuRadioItem
                    key={option.value}
                    value={option.value}
                  >
                    {option.label}
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuSubContent>
          </DropdownMenuSub>
          <DropdownMenuItem
            onSelect={() =>
              void navigate({
                to: '/status'
              })
            }
          >
            <ActivityIcon />
            Systemstatus
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={handleSignOut}>
            <LogOutIcon />
            Logga ut
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <MembersDrawer
        open={membersOpen}
        onOpenChange={setMembersOpen}
      />
      <SettingsDrawer
        open={settingsOpen}
        onOpenChange={setSettingsOpen}
      />
    </>
  )
}
