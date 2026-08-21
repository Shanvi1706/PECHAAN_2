import { StrictMode, useState, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'
import SplashScreen from './components/SplashScreen.jsx'
import { ThemeProvider } from './theme.jsx'

function Root() {
  const [showSplash, setShowSplash] = useState(true)

  useEffect(() => {
    const t = setTimeout(() => setShowSplash(false), 3300)
    return () => clearTimeout(t)
  }, [])

  return (
    <>
      {showSplash && <SplashScreen />}
      <div
        style={{
          opacity: showSplash ? 0 : 1,
          transition: showSplash ? 'none' : 'opacity 0.4s ease-in',
        }}
      >
        <App />
      </div>
    </>
  )
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ThemeProvider>
      <Root />
    </ThemeProvider>
  </StrictMode>,
)
