import { useState } from 'react'
import { cn } from '@/lib/utils'

type AvatarProps = {
  /** Picture URL. Falls back to initials when missing or broken. */
  src?: string | null
  /** Used for the initials and the alt text. */
  name: string
  className?: string
}

export function initials(name: string) {
  const parts = name.trim().split(/\s+/).filter(Boolean)
  const letters =
    parts.length > 1
      ? [
          parts[0],
          parts[parts.length - 1]
        ]
      : parts
  return letters.map((part) => part[0]?.toUpperCase() ?? '').join('') || '?'
}

/** A round picture of a person, with their initials as the fallback. */
export function Avatar({ src, name, className }: AvatarProps) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null)
  const showImage = src && src !== failedSrc

  return (
    <span
      className={cn(
        'relative flex size-8 shrink-0 select-none items-center justify-center overflow-hidden rounded-full bg-muted font-medium text-muted-foreground text-xs',
        className
      )}
    >
      {showImage ? (
        <img
          src={src}
          alt={name}
          className="size-full object-cover"
          onError={() => setFailedSrc(src)}
        />
      ) : (
        <span
          role="img"
          aria-label={name}
        >
          {initials(name)}
        </span>
      )}
    </span>
  )
}
