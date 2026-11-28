import './offline/register'
// Import the page-switching tools
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
// Import the spinner icon
import { Loader2 } from 'lucide-react'
// Import our login information tools
import { AuthProvider, useAuth } from './AuthContext'
// Import our screens
import AccountGate from './components/AccountGate'
import AdminGate from './components/AdminGate'
import Layout from './components/Layout'
import TenantGate from './components/TenantGate'
import Login from './pages/Login'
import Dashboard from './pages/Dashboard'
import Properties from './pages/Properties'
import PropertyDetail from './pages/PropertyDetail'
import Tenants from './pages/Tenants'
import TenantDetail from './pages/TenantDetail'
import Bills from './pages/Bills'
import Payments from './pages/Payments'
import Repairs from './pages/Repairs'
import Team from './pages/Team'
import Work from './pages/Work'
import Setup from './pages/Setup'
import QuickSetup from './pages/QuickSetup'
import RentTax from './pages/RentTax'
import LateFees from './pages/LateFees'
import Settlements from './pages/Settlements'
import Settlement from './pages/Settlement'
import Reconcile from './pages/Reconcile'
import PaybillPayments from './pages/PaybillPayments'
import GettingStarted from './pages/GettingStarted'
import More from './pages/More'
import Owing from './pages/Owing'
import Expenses from './pages/Expenses'
import Reports from './pages/Reports'
import Documents from './pages/Documents'
import Tasks from './pages/Tasks'
import Inspection from './pages/Inspection'
import Account from './pages/Account'
import Activity from './pages/Activity'
import Listings from './pages/Listings'
import PublicListing from './pages/PublicListing'
import Terms from './pages/Terms'
import Privacy from './pages/Privacy'
import Notices from './pages/Notices'
import PortalAccess from './pages/PortalAccess'
import PortalHome from './pages/PortalHome'
import PortalRepairs from './pages/PortalRepairs'
import PortalNotices from './pages/PortalNotices'
import PortalAccount from './pages/PortalAccount'
import AdminOverview from './pages/AdminOverview'
import AdminAccounts from './pages/AdminAccounts'
import AdminRecords from './pages/AdminRecords'
import AdminSignins from './pages/AdminSignins'
import AdminDemo from './pages/AdminDemo'

// Decide which screen to show
function Screens() {
  // Know which address we are on
  const location = useLocation()
  // Find out if we are still checking the saved token, and who is logged in
  const { user, loading } = useAuth()

  // Public listing pages are for anyone, so they never ask for a login
  if (location.pathname.startsWith('/l/')) {
    return (
      <Routes>
        <Route path="/l/:token" element={<PublicListing />} />
      </Routes>
    )
  }
    // The Terms and Privacy Policy are public too, so they never ask for a login
  const legalPath = location.pathname.replace(/\/$/, '')
  if (legalPath === '/terms' || legalPath === '/privacy') {
    return (
      <Routes>
        <Route path="/terms" element={<Terms />} />
        <Route path="/privacy" element={<Privacy />} />
      </Routes>
    )
  }
  // While checking, show a spinner
  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center text-forest-700">
        <Loader2 className="animate-spin" size={32} />
      </div>
    )
  }
  // Not logged in? Show the login screen
  if (!user) return <Login />

  // The admin gets the admin pages (after 2-step login is on)
  if (user.role === 'admin') {
    return (
      <Routes>
        <Route element={<Layout />}>
          <Route path="account" element={<Account />} />
          <Route element={<AdminGate />}>
            <Route index element={<AdminOverview />} />
            <Route path="accounts" element={<AdminAccounts />} />
            <Route path="records" element={<AdminRecords />} />
            <Route path="activity" element={<AdminSignins />} />
            <Route path="demo" element={<AdminDemo />} />
            {/* Any other address goes back to the admin overview */}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Route>
      </Routes>
    )
  }

  // A tenant gets the portal (after choosing their own password if they still have a temporary one)
  if (user.role === 'tenant') {
    return (
      <Routes>
        <Route element={<TenantGate />}>
          <Route element={<Layout />}>
            <Route index element={<PortalHome />} />
            <Route path="repairs" element={<PortalRepairs />} />
            <Route path="notices" element={<PortalNotices />} />
            <Route path="account" element={<PortalAccount />} />
            {/* Any other address goes back to the tenant home */}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Route>
      </Routes>
    )
  }

  // A caretaker gets their home screen, repairs, the checklists, and their account
  if (user.role === 'caretaker') {
    return (
      <Routes>
        <Route element={<AccountGate />}>
          <Route element={<Layout />}>
            <Route index element={<Work />} />
            <Route path="repairs" element={<Repairs />} />
            <Route path="leases/:leaseId/inspection/:kind" element={<Inspection />} />
            <Route path="account" element={<Account />} />
            {/* Any other address goes back to the caretaker home */}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Route>
      </Routes>
    )
  }

  // An owner gets everything (after choosing their own password if they still have a temporary one)
  return (
    <Routes>
      <Route element={<AccountGate />}>
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="properties" element={<Properties />} />
          <Route path="properties/:id" element={<PropertyDetail />} />
          <Route path="tenants" element={<Tenants />} />
          <Route path="tenants/:id" element={<TenantDetail />} />
          <Route path="leases/:leaseId/inspection/:kind" element={<Inspection />} />
          <Route path="payments" element={<Payments />} />
          <Route path="more" element={<More />} />
          <Route path="quick-setup" element={<QuickSetup />} />
          <Route path="tax" element={<RentTax />} />
          <Route path="late-fees" element={<LateFees />} />
          <Route path="settlements" element={<Settlements />} />
          <Route path="settlements/:leaseId" element={<Settlement />} />
          <Route path="reconcile" element={<Reconcile />} />
          <Route path="paybill" element={<PaybillPayments />} />
          <Route path="getting-started" element={<GettingStarted />} />
          <Route path="owing" element={<Owing />} />
          <Route path="listings" element={<Listings />} />
          <Route path="notices" element={<Notices />} />
          <Route path="portal-access" element={<PortalAccess />} />
          <Route path="bills" element={<Bills />} />
          <Route path="repairs" element={<Repairs />} />
          <Route path="expenses" element={<Expenses />} />
          <Route path="reports" element={<Reports />} />
          <Route path="documents" element={<Documents />} />
          <Route path="tasks" element={<Tasks />} />
          <Route path="team" element={<Team />} />
          <Route path="activity" element={<Activity />} />
          <Route path="setup" element={<Setup />} />
          <Route path="account" element={<Account />} />
          {/* Any other address goes back to the dashboard */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Route>
    </Routes>
  )
}

// The main app: wrap everything so every screen can read the login information
export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Screens />
      </AuthProvider>
    </BrowserRouter>
  )
}