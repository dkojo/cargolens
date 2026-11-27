import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { Shell } from './components/Shell'
import { Spinner } from './components/ui'
import { useAuth } from './lib/auth'
import AuditPage from './pages/Audit'
import HowItWorks from './pages/HowItWorks'
import Login from './pages/Login'
import Queue from './pages/Queue'
import ShipmentPage from './pages/Shipment'

// Charts (recharts) load only when the dashboard is opened.
const Dashboard = lazy(() => import('./pages/Dashboard'))

export default function App() {
  const { user, loading } = useAuth()
  if (loading) return <Spinner />
  if (!user) return <Login />
  const canSupervise = user.role === 'supervisor' || user.role === 'auditor'
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Queue />} />
        <Route path="/shipments/:id" element={<ShipmentPage />} />
        <Route path="/dashboard" element={canSupervise ? <Suspense fallback={<Spinner />}><Dashboard /></Suspense> : <Navigate to="/" />} />
        <Route path="/audit" element={canSupervise ? <AuditPage /> : <Navigate to="/" />} />
        <Route path="/how-it-works" element={<HowItWorks />} />
        <Route path="*" element={<Navigate to="/" />} />
      </Routes>
    </Shell>
  )
}
