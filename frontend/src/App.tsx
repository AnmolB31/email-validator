import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ErrorPage } from "./components/ErrorPage";
import { LoadingSpinner } from "./components/LoadingSpinner";
import { ProtectedRoute } from "./auth/ProtectedRoute";
import { ServiceRoute } from "./auth/ServiceRoute";
import { AdminLayout } from "./layouts/AdminLayout";
import { AppLayout } from "./layouts/AppLayout";
import { Dashboard } from "./pages/Dashboard";
import { Login } from "./pages/Login";
import { Register } from "./pages/Register";
import { ForgotPassword } from "./pages/ForgotPassword";
import { ResetPassword } from "./pages/ResetPassword";
import { Unsubscribe } from "./pages/Unsubscribe";
import { VerifyEmail } from "./pages/VerifyEmail";
import { Services } from "./pages/Services";
import { Verify } from "./pages/Verify";

// Pages loaded on demand to keep the first download small
const AdminAnalyticsPage = lazy(() => import("./pages/admin/AdminAnalytics").then((mod) => ({ default: mod.AdminAnalyticsPage })));
const AdminMonitoringPage = lazy(() => import("./pages/admin/AdminMonitoring").then((mod) => ({ default: mod.AdminMonitoringPage })));
const AdminPlansPage = lazy(() => import("./pages/admin/AdminPlans").then((mod) => ({ default: mod.AdminPlansPage })));
const AdminQueriesPage = lazy(() => import("./pages/admin/AdminQueries").then((mod) => ({ default: mod.AdminQueriesPage })));
const AdminUploadsPage = lazy(() => import("./pages/admin/AdminUploads").then((mod) => ({ default: mod.AdminUploadsPage })));
const AdminUsers = lazy(() => import("./pages/AdminUsers").then((mod) => ({ default: mod.AdminUsers })));
const ApiDocs = lazy(() => import("./pages/ApiDocs").then((mod) => ({ default: mod.ApiDocs })));
const AccountPage = lazy(() => import("./pages/Account").then((mod) => ({ default: mod.AccountPage })));
const SettingsPage = lazy(() => import("./pages/Settings").then((mod) => ({ default: mod.SettingsPage })));
const PricingPage = lazy(() => import("./pages/Pricing").then((mod) => ({ default: mod.PricingPage })));
const CreditsPage = lazy(() => import("./pages/Credits").then((mod) => ({ default: mod.CreditsPage })));
const BlacklistMonitor = lazy(() => import("./pages/services/BlacklistMonitor").then((mod) => ({ default: mod.BlacklistMonitor })));
const DeliverabilityDashboard = lazy(() => import("./pages/services/DeliverabilityDashboard").then((mod) => ({ default: mod.DeliverabilityDashboard })));
const DmarcMonitor = lazy(() => import("./pages/services/DmarcMonitor").then((mod) => ({ default: mod.DmarcMonitor })));
const EmailActivity = lazy(() => import("./pages/services/EmailActivity").then((mod) => ({ default: mod.EmailActivity })));
const EmailFinder = lazy(() => import("./pages/services/EmailFinder").then((mod) => ({ default: mod.EmailFinder })));
const EmailScoring = lazy(() => import("./pages/services/EmailScoring").then((mod) => ({ default: mod.EmailScoring })));
const EmailWarmup = lazy(() => import("./pages/services/EmailWarmup").then((mod) => ({ default: mod.EmailWarmup })));
const InboxPlacement = lazy(() => import("./pages/services/InboxPlacement").then((mod) => ({ default: mod.InboxPlacement })));
const ServerTesting = lazy(() => import("./pages/services/ServerTesting").then((mod) => ({ default: mod.ServerTesting })));
const History = lazy(() => import("./pages/History").then((mod) => ({ default: mod.History })));
const BulkVerify = lazy(() => import("./pages/BulkVerify").then((mod) => ({ default: mod.BulkVerify })));

export default function App() {
  const { pathname } = useLocation();
  return (
    <ErrorBoundary resetKey={pathname}>
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[var(--bg)]">
          <LoadingSpinner />
        </div>
      }
    >
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route path="/unsubscribe" element={<Unsubscribe />} />

      {/* End-user product workspace — admins are redirected away */}
      <Route element={<ProtectedRoute />}>
        <Route element={<AppLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="services" element={<Services />} />
          <Route path="history" element={<History />} />
          <Route path="pricing" element={<PricingPage />} />
          <Route path="credits" element={<CreditsPage />} />
          <Route path="api-docs" element={<ApiDocs />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="account" element={<AccountPage />} />

          <Route element={<ServiceRoute service="verify" />}>
            <Route path="verify" element={<Verify />} />
          </Route>
          <Route element={<ServiceRoute service="bulk" />}>
            <Route path="bulk" element={<BulkVerify />} />
          </Route>
          <Route element={<ServiceRoute service="scoring" />}>
            <Route path="services/scoring" element={<EmailScoring />} />
          </Route>
          <Route element={<ServiceRoute service="finder" />}>
            <Route path="services/finder" element={<EmailFinder />} />
          </Route>
          <Route element={<ServiceRoute service="activity" />}>
            <Route path="services/activity" element={<EmailActivity />} />
          </Route>
          <Route element={<ServiceRoute service="warmup" />}>
            <Route path="services/warmup" element={<EmailWarmup />} />
          </Route>
          <Route element={<ServiceRoute service="placement" />}>
            <Route path="services/placement" element={<InboxPlacement />} />
          </Route>
          <Route element={<ServiceRoute service="server_test" />}>
            <Route path="services/server-test" element={<ServerTesting />} />
          </Route>
          <Route element={<ServiceRoute service="blacklist" />}>
            <Route path="services/blacklist" element={<BlacklistMonitor />} />
          </Route>
          <Route element={<ServiceRoute service="dmarc" />}>
            <Route path="services/dmarc" element={<DmarcMonitor />} />
          </Route>
          <Route element={<ServiceRoute service="deliverability" />}>
            <Route path="services/deliverability" element={<DeliverabilityDashboard />} />
          </Route>
        </Route>
      </Route>

      {/* Provider console — ops only */}
      <Route element={<ProtectedRoute adminOnly />}>
        <Route path="/admin" element={<AdminLayout />}>
          <Route index element={<AdminMonitoringPage />} />
          <Route path="users" element={<AdminUsers />} />
          <Route path="uploads" element={<AdminUploadsPage />} />
          <Route path="plans" element={<AdminPlansPage />} />
          <Route path="analytics" element={<AdminAnalyticsPage />} />
          <Route path="queries" element={<AdminQueriesPage />} />
          <Route path="account" element={<AccountPage />} />
          <Route path="credits" element={<Navigate to="/admin/plans" replace />} />
          <Route path="sessions" element={<Navigate to="/admin" replace />} />
          <Route path="system" element={<Navigate to="/admin" replace />} />
        </Route>
      </Route>

      <Route
        path="*"
        element={
          <ErrorPage
            code="404"
            mood="lost"
            title="This page got lost in the mail"
            description="This page does not exist or has moved. Check the address, or go back to the home page."
          />
        }
      />
    </Routes>
    </Suspense>
    </ErrorBoundary>
  );
}
