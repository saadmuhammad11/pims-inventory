import {
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  useEffect,
  useRef,
  useState,
} from 'react'

import { moveTo } from '@/features/reference/fieldKey'

/**
 * Drag-to-reorder for a vertical list, built on pointer events so it works
 * with a finger as well as a mouse (HTML5 drag and drop does not fire on
 * touch screens). The handle also takes the arrow keys.
 *
 * `order` is what to render: the saved order, or the in-progress one while
 * a row is being dragged. `onCommit` is called once, on drop, if it changed.
 */
export function useDragReorder(ids: number[], onCommit: (ids: number[]) => void) {
  const [drag, setDrag] = useState<{ id: number; order: number[] } | null>(null)
  const rows = useRef(new Map<number, HTMLElement>())
  const latest = useRef({ drag, ids, onCommit })
  latest.current = { drag, ids, onCommit }

  const draggingId = drag?.id ?? null

  useEffect(() => {
    if (draggingId === null) return

    function onMove(event: PointerEvent) {
      const current = latest.current.drag
      if (!current) return
      // The row goes after every other row whose middle is above the pointer.
      let index = 0
      for (const id of current.order) {
        if (id === current.id) continue
        const rect = rows.current.get(id)?.getBoundingClientRect()
        if (rect && rect.top + rect.height / 2 < event.clientY) index += 1
      }
      const order = moveTo(current.order, current.id, index)
      if (order.some((id, i) => id !== current.order[i])) setDrag({ id: current.id, order })
    }

    function onUp() {
      const { drag: current, ids: saved, onCommit: commit } = latest.current
      setDrag(null)
      if (current && current.order.some((id, i) => id !== saved[i])) commit(current.order)
    }

    const onCancel = () => setDrag(null)
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && setDrag(null)

    document.addEventListener('pointermove', onMove)
    document.addEventListener('pointerup', onUp)
    document.addEventListener('pointercancel', onCancel)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointermove', onMove)
      document.removeEventListener('pointerup', onUp)
      document.removeEventListener('pointercancel', onCancel)
      document.removeEventListener('keydown', onKey)
    }
  }, [draggingId])

  // Keep the dragged row on screen as it passes the edge of a long list.
  const position = drag ? drag.order.indexOf(drag.id) : -1
  useEffect(() => {
    if (draggingId !== null) rows.current.get(draggingId)?.scrollIntoView({ block: 'nearest' })
  }, [draggingId, position])

  return {
    order: drag?.order ?? ids,
    draggingId,
    rowRef: (id: number) => (element: HTMLElement | null) => {
      if (element) rows.current.set(id, element)
      else rows.current.delete(id)
    },
    /** Spread onto the drag handle (a button). */
    handleProps: (id: number) => ({
      onPointerDown: (event: ReactPointerEvent) => {
        if (event.pointerType === 'mouse' && event.button !== 0) return
        event.preventDefault() // no text selection while dragging
        setDrag({ id, order: ids })
      },
      onKeyDown: (event: ReactKeyboardEvent) => {
        if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return
        event.preventDefault()
        const index = ids.indexOf(id) + (event.key === 'ArrowUp' ? -1 : 1)
        if (index >= 0 && index < ids.length) onCommit(moveTo(ids, id, index))
      },
    }),
  }
}
