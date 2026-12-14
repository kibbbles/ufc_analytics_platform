import { useState, useRef, useEffect } from 'react'
import ChatPanel from './ChatPanel'
import { STEP_ASIDE, useLiveCardInView } from '@hooks/useLiveCardInView'
import { SCROLL_ASIDE, useScrollingDown } from '@hooks/useScrollingDown'

export default function ChatWidget() {
  const [open, setOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)
  const stepAside = useLiveCardInView() && !open
  const scrollAside = useScrollingDown() && !open

  useEffect(() => {
    if (!open) return
    function handleClick(e: MouseEvent) {
      const target = e.target as Element
      if (containerRef.current && !containerRef.current.contains(target)) {
        // Stay open if clicking an interactive element (links, buttons, inputs, etc.)
        if (
          target.closest(
            'a, button, input, textarea, select, [role="button"], [role="tab"], [role="link"]',
          )
        )
          return
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClick)
    return () => document.removeEventListener('mousedown', handleClick)
  }, [open])

  return (
    <div
      ref={containerRef}
      className={`fixed bottom-4 right-3 sm:right-5 z-50 flex flex-col items-end gap-3 transition-[opacity,visibility] duration-200 motion-reduce:transition-none ${stepAside ? STEP_ASIDE : ''} ${scrollAside ? SCROLL_ASIDE : ''}`}
    >
      {open && <ChatPanel onClose={() => setOpen(false)} />}
      <button
        onClick={() => setOpen(o => !o)}
        aria-label={open ? 'Close UFC chat assistant' : 'Open UFC chat assistant'}
        className="w-14 h-14 rounded-full bg-[var(--color-primary)] hover:bg-[var(--color-primary-hover)] text-white shadow-lg flex items-center justify-center transition-colors"
      >
        {open ? (
          <svg
            className="h-6 w-6"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={2.5}
          >
            <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
          </svg>
        ) : (
          <svg
            className="h-6 w-6"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            strokeWidth={2}
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M8.625 12a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0H8.25m4.125 0a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0H12m4.125 0a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0h-.375M21 12c0 4.556-4.03 8.25-9 8.25a9.764 9.764 0 01-2.555-.337A5.972 5.972 0 015.41 20.97a5.969 5.969 0 01-.474-.065 4.48 4.48 0 00.978-2.025c.09-.457-.133-.901-.467-1.226C3.93 16.178 3 14.189 3 12c0-4.556 4.03-8.25 9-8.25s9 3.694 9 8.25z"
            />
          </svg>
        )}
      </button>
    </div>
  )
}
