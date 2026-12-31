// Full class names, so Tailwind finds them. The same colours as the media card badges.
export const MEDIA_COLOR = Object.freeze({
  movie: { text: 'text-blue-500', bg: 'bg-blue-500' },
  tv: { text: 'text-brand-500', bg: 'bg-brand-500' },
  anime: { text: 'text-rose-500', bg: 'bg-rose-500' },
  manga: { text: 'text-emerald-600', bg: 'bg-emerald-600' },
} as const)

export const STATUS_COLOR = Object.freeze({
  watching: { text: 'text-brand-500', bg: 'bg-brand-500' },
  watched: { text: 'text-emerald-600', bg: 'bg-emerald-600' },
  plan_to_watch: { text: 'text-indigo-600', bg: 'bg-indigo-600' },
  dropped: { text: 'text-rose-600', bg: 'bg-rose-600' },
  paused: { text: 'text-amber-600', bg: 'bg-amber-600' },
} as const)
