import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// IBM Plex, self-hosted. Each weight's files download only when a page uses it.
import '@fontsource/ibm-plex-sans/400.css'
import '@fontsource/ibm-plex-sans/400-italic.css'
import '@fontsource/ibm-plex-sans/500.css'
import '@fontsource/ibm-plex-sans/600.css'
import '@fontsource/ibm-plex-sans/700.css'
import '@fontsource/ibm-plex-mono/400.css'
import '@fontsource/ibm-plex-mono/500.css'
import '@fontsource/ibm-plex-mono/600.css'
import '@fontsource/ibm-plex-mono/700.css'
import './index.css'
import App from './App.tsx'
import { ThemeProvider } from '@components/layout'
import { AppProvider } from '@store/AppContext'
import { CalculatorProvider } from '@store/CalculatorContext'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider>
      <AppProvider>
        <CalculatorProvider>
          <App />
        </CalculatorProvider>
      </AppProvider>
    </ThemeProvider>
  </StrictMode>,
)
