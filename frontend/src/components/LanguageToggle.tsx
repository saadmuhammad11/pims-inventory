import { type Language, setLanguage } from '@/lib/i18n/language'

const CHOICES: { value: Language; label: string }[] = [
  { value: 'ur', label: 'اردو' },
  { value: 'en', label: 'English' },
]

interface LanguageToggleProps {
  /** The language in force (the choice, or the default for this person). */
  language: Language
  label: string
  compact?: boolean
}

/** Urdu / English. Each name is written in its own language. */
export function LanguageToggle({ language, label, compact = false }: LanguageToggleProps) {
  return (
    <div
      role="group"
      aria-label={label}
      dir="ltr"
      className="inline-flex rounded-full border border-neutral-300 bg-white p-1"
    >
      {CHOICES.map((choice) => (
        <button
          key={choice.value}
          type="button"
          lang={choice.value}
          aria-pressed={language === choice.value}
          onClick={() => setLanguage(choice.value)}
          className={`rounded-full font-medium transition-colors ${
            compact ? 'min-h-9 px-3 text-sm' : 'min-h-11 px-5 text-base'
          } ${
            language === choice.value
              ? 'bg-secondary-600 text-white'
              : 'text-neutral-700 hover:bg-neutral-100'
          }`}
        >
          {choice.label}
        </button>
      ))}
    </div>
  )
}
