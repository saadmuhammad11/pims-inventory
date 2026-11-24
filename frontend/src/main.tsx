import './index.css'

import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router'

import { markDocumentLanguage } from '@/lib/i18n/language'
import { queryClient } from '@/lib/queryClient'
import { pushSupport, registerServiceWorker } from '@/lib/push/device'
import { router } from '@/router'

markDocumentLanguage()

// The service worker makes the app installable and receives notifications.
// Failing to register (old browser, certificate not trusted yet) must never
// stop the app: the Notifications and set-up pages explain what to do.
if (pushSupport() === 'supported') void registerServiceWorker().catch(() => undefined)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
)
