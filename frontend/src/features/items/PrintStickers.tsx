import { useState } from 'react'

import { Button, ErrorNote, Modal, SelectField, TextField } from '@/components/ui'
import { fetchStickerSheet } from '@/features/items/api'
import type { SheetLayout } from '@/features/items/types'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

// `size` is a product code and a measurement: the same in every language.
const LAYOUTS: { value: SheetLayout; size: string; perSheet: number }[] = [
  { value: 'a4_21', size: '63.5 × 38.1 mm (Avery L7160)', perSheet: 21 },
  { value: 'a4_24', size: '63.5 × 33.9 mm (Avery L7159)', perSheet: 24 },
  { value: 'a4_14', size: '99.1 × 38.1 mm (Avery L7163)', perSheet: 14 },
]
const LAYOUT_KEY = 'pims.stickerLayout'

function rememberedLayout(): SheetLayout {
  try {
    const stored = localStorage.getItem(LAYOUT_KEY)
    return LAYOUTS.some((layout) => layout.value === stored) ? (stored as SheetLayout) : 'a4_21'
  } catch {
    return 'a4_21'
  }
}

interface PrintStickersProps {
  itemIds: number[]
  label?: string
  variant?: 'primary' | 'secondary'
  className?: string
}

/** Button + dialog that opens a printable PDF of QR stickers in a new tab. */
export function PrintStickers({
  itemIds,
  label,
  variant = 'secondary',
  className,
}: PrintStickersProps) {
  const { tr } = useTr()
  const [open, setOpen] = useState(false)
  const [layout, setLayout] = useState<SheetLayout>(rememberedLayout)
  const [start, setStart] = useState('1')
  const [error, setError] = useState<string | null>(null)
  const [working, setWorking] = useState(false)
  const perSheet = LAYOUTS.find((option) => option.value === layout)!.perSheet

  async function print() {
    setError(null)
    setWorking(true)
    // Opened before the request so the browser treats it as a user-initiated
    // tab, not a pop-up to block.
    const tab = window.open('', '_blank')
    try {
      const position = Math.min(Math.max(Number(start) || 1, 1), perSheet)
      const pdf = await fetchStickerSheet(itemIds, layout, position)
      const url = URL.createObjectURL(pdf)
      if (tab) tab.location.href = url
      else window.location.href = url // pop-ups blocked: show it in this tab
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
      try {
        localStorage.setItem(LAYOUT_KEY, layout)
      } catch {
        // remembering the layout is only a convenience
      }
      setOpen(false)
    } catch (e) {
      tab?.close()
      setError(errorMessage(e))
    } finally {
      setWorking(false)
    }
  }

  return (
    <>
      <Button
        variant={variant}
        className={className}
        disabled={itemIds.length === 0}
        onClick={() => setOpen(true)}
      >
        {label ?? tr('Print QR sticker')}
      </Button>
      {open && (
        <Modal title={tr('Print QR stickers')} onClose={() => setOpen(false)}>
          <div className="space-y-4">
            <p className="text-sm text-neutral-600">
              {itemIds.length === 1
                ? tr('1 sticker.')
                : tr('{count} stickers.', { count: itemIds.length })}{' '}
              {tr('Each shows the QR code, asset ID, item name and department.')}
            </p>
            <SelectField
              label={tr('Sticker sheet')}
              value={layout}
              onChange={(e) => setLayout(e.target.value as SheetLayout)}
            >
              {LAYOUTS.map((option) => (
                <option key={option.value} value={option.value}>
                  {tr('{count} per A4 sheet', { count: option.perSheet })} — {option.size}
                </option>
              ))}
            </SelectField>
            <TextField
              label={tr('Start at label')}
              type="number"
              inputMode="numeric"
              min={1}
              max={perSheet}
              value={start}
              onChange={(e) => setStart(e.target.value)}
              hint={tr(
                '1 = top-left, counted across then down (1–{perSheet}). Use this to finish a part-used sheet.',
                { perSheet },
              )}
            />
            <p className="rounded-lg bg-neutral-50 px-3 py-2 text-xs text-neutral-600">
              {tr('In the print dialog choose')} <strong>{tr('Actual size / 100%')}</strong>
              {tr(', not “Fit to page”, or the stickers will not line up.')}
            </p>
            <ErrorNote>{error}</ErrorNote>
            <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
              <Button variant="secondary" onClick={() => setOpen(false)}>
                {tr('Cancel')}
              </Button>
              <Button onClick={() => void print()} disabled={working}>
                {working ? tr('Preparing…') : tr('Open PDF')}
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </>
  )
}
