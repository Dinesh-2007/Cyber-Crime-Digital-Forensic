import { useEffect, useMemo, useState } from 'react'
import { BrowserRouter, Link, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  Activity, Bell, BookOpenCheck, Bot, ChevronDown, ChevronRight,
  CircleHelp, Database, FileClock, FileText, FolderKanban, GitBranch,
  Layers, LayoutDashboard, ListChecks, LogOut, Menu, Moon, PanelLeftClose, PanelLeftOpen,
  Search, Settings, Shield, ShieldAlert, Sun, UsersRound, X,
} from 'lucide-react'
import { api, getToken, tokenKey } from './api'
import { qk } from './query-keys'
import { ThemeProvider } from './lib/theme'
import { useTheme } from './lib/theme-context'
import { CommandSearchModal } from './components/CommandSearchModal'
import { CaseShell } from './components/CaseShell'
import {
  DashboardPage, CaseListPage, CreateCasePage, CaseOverviewPage, EvidencePage,
  UploadPage, EvidenceViewerPage, ProcessingPage, SchemasPage, EntityPage, EntityDetailPage,
  GraphPage, TimelinePage, FindingsPage, CopilotPage, ReportsPage, ReportViewerPage,
  EvaluationPage, SettingsPage,
} from './pages'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Card, StatusPill } from './components/common'
import type { CaseRecord, DashboardRecord } from './types'

function LoginPage({ onLogin }: { onLogin: () => void }) {
  const navigate = useNavigate()
  const { theme, toggleTheme } = useTheme()
  const [errorMessage, setErrorMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const formSchema = z.object({
    email: z.string().email('Enter a valid investigator email.'),
    password: z.string().min(1, 'Enter your password.'),
  })
  const { register, handleSubmit, formState: { errors } } = useForm<{ email: string; password: string }>({
    resolver: zodResolver(formSchema),
    defaultValues: { email: 'investigator@cybertrace.ai', password: '' },
  })
  const submit = handleSubmit(async (values) => {
    setBusy(true)
    setErrorMessage('')
    try {
      const result = await api.login(values.email, values.password)
      window.localStorage.setItem(tokenKey, result.access_token)
      onLogin()
      navigate('/dashboard')
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Sign in could not be completed.')
    } finally {
      setBusy(false)
    }
  })

  return (
    <div className="login-screen">
      <div className="login-hero">
        <div className="login-top-row">
          <Link to="/login" className="brand-lockup">
            <span className="brand-shield"><Shield size={23} fill="currentColor" /></span>
            <span><b>CyberTrace <em>AI</em></b><small>Evidence-Backed Investigation Platform</small></span>
          </Link>
          <button
            type="button"
            className="icon-button"
            aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            onClick={toggleTheme}
          >
            {theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
          </button>
        </div>
        <div className="hero-copy">
          <div className="hero-kicker">Evidence-led investigation</div>
          <h1>Bring every digital clue<br /><span>into focus.</span></h1>
          <p>Trace evidence, entities, relationships, and events in one deterministic, source-linked investigation workspace.</p>
          <div className="hero-features">
            <span><Database size={16} /> Multi-source evidence vault</span>
            <span><GitBranch size={16} /> Exact co-occurrence graph</span>
            <span><FileClock size={16} /> Source-linked timelines</span>
            <span><BookOpenCheck size={16} /> Traceable JSON reports</span>
          </div>
        </div>
        <div className="hero-footer">Built for careful, explainable digital investigations · No generative AI</div>
      </div>
      <div className="login-panel-wrap">
        <Card className="login-card">
          <div className="login-icon"><Shield size={22} fill="currentColor" /></div>
          <h2>Welcome back</h2>
          <p>Sign in to your investigator account</p>
          <form onSubmit={submit} noValidate>
            <label>
              Email or username
              <input type="email" autoComplete="username" {...register('email')} aria-invalid={Boolean(errors.email)} />
            </label>
            {errors.email && <small className="field-error">{errors.email.message}</small>}
            <label>
              Password
              <input type="password" autoComplete="current-password" {...register('password')} aria-invalid={Boolean(errors.password)} />
            </label>
            {errors.password && <small className="field-error">{errors.password.message}</small>}
            {errorMessage && <div className="inline-alert danger" role="alert">{errorMessage}</div>}
            <button className="button button-primary button-full" type="submit" disabled={busy}>
              {busy ? 'Signing in…' : 'Sign in'}
            </button>
          </form>
          <div className="login-note"><Shield size={14} /> Authorized investigator access</div>
          <small className="demo-hint">For local demo credentials, see the project README.</small>
        </Card>
      </div>
    </div>
  )
}

function RequireAuth({ authenticated }: { authenticated: boolean }) {
  const location = useLocation()
  return authenticated ? <Outlet /> : <Navigate to="/login" replace state={{ from: location.pathname }} />
}

function CaseWorkspaceOutlet() {
  return (
    <CaseShell>
      <Outlet />
    </CaseShell>
  )
}

const globalNav = [
  { label: 'Dashboard', to: '/dashboard', suffix: undefined, icon: LayoutDashboard },
  { label: 'Cases', to: '/cases', suffix: undefined, icon: FolderKanban },
  { label: 'Evidence', to: '', suffix: '/evidence', icon: Database },
  { label: 'Schema & Mapping', to: '', suffix: '/schemas', icon: Layers },
  { label: 'Processing', to: '', suffix: '/processing', icon: Activity },
  { label: 'Entities', to: '', suffix: '/entities', icon: UsersRound },
  { label: 'Relationship Graph', to: '', suffix: '/graph', icon: GitBranch },
  { label: 'Timeline', to: '', suffix: '/timeline', icon: FileClock },
  { label: 'Patterns & Alerts', to: '', suffix: '/patterns', icon: ShieldAlert },
  { label: 'AI Copilot', to: '', suffix: '/copilot', icon: Bot },
  { label: 'Reports', to: '', suffix: '/reports', icon: FileText },
  { label: 'Evaluation', to: '', suffix: '/evaluation', icon: ListChecks },
]

function Layout() {
  const location = useLocation()
  const navigate = useNavigate()
  const { theme, toggleTheme } = useTheme()
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false)
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => window.localStorage.getItem('cybertrace.sidebar-collapsed') === '1')
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [userMenuOpen, setUserMenuOpen] = useState(false)
  const [commandOpen, setCommandOpen] = useState(false)

  const routeCaseId = location.pathname.match(/^\/cases\/([^/]+)/)?.[1]
  const isCaseWorkspace = Boolean(routeCaseId && !['new'].includes(routeCaseId))
  const [preferredCaseId, setPreferredCaseId] = useState(() => window.localStorage.getItem('cybertrace.active-case') || '')

  const dashboard = useQuery<DashboardRecord>({ queryKey: qk.dashboard, queryFn: api.dashboard })
  const casesQuery = useQuery<CaseRecord[]>({
    queryKey: qk.cases({ page: 1, page_size: 100 }),
    queryFn: () => api.cases({ page: 1, page_size: 100 }),
  })
  const health = useQuery({
    queryKey: qk.health,
    queryFn: api.healthReady,
    retry: 1,
    refetchInterval: 30_000,
    staleTime: 10_000,
  })

  const caseOptions = useMemo(
    () => casesQuery.data ?? dashboard.data?.recent_cases ?? [],
    [casesQuery.data, dashboard.data?.recent_cases],
  )
  const rememberedCaseId = caseOptions.some((item) => item.id === preferredCaseId) ? preferredCaseId : ''
  const caseId = isCaseWorkspace && routeCaseId ? routeCaseId : rememberedCaseId || caseOptions[0]?.id || ''
  const caseQuery = useQuery({ queryKey: qk.case(caseId), queryFn: () => api.case(caseId), enabled: Boolean(caseId) })
  const currentPath = location.pathname

  useEffect(() => {
    window.localStorage.setItem('cybertrace.sidebar-collapsed', sidebarCollapsed ? '1' : '0')
  }, [sidebarCollapsed])

  useEffect(() => {
    if (isCaseWorkspace && routeCaseId) {
      setPreferredCaseId(routeCaseId)
      window.localStorage.setItem('cybertrace.active-case', routeCaseId)
    } else if (!preferredCaseId && caseOptions[0]) {
      const firstCaseId = caseOptions[0].id
      setPreferredCaseId(firstCaseId)
      window.localStorage.setItem('cybertrace.active-case', firstCaseId)
    }
  }, [isCaseWorkspace, routeCaseId, preferredCaseId, caseOptions])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setCommandOpen((open) => !open)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  const activeNav = (item: (typeof globalNav)[number]) => {
    if (!item.suffix) {
      return item.to === '/cases'
        ? currentPath === '/cases' || currentPath === '/cases/new'
        : currentPath === item.to || currentPath.startsWith(`${item.to}/`) || (item.to === '/dashboard' && currentPath === '/')
    }
    const to = caseId ? `/cases/${caseId}${item.suffix}` : ''
    return Boolean(to && (currentPath === to || currentPath.startsWith(`${to}/`)))
  }

  const logout = () => {
    window.localStorage.removeItem(tokenKey)
    window.location.assign('/login')
  }

  const currentCase = caseQuery.data || caseOptions.find((item) => item.id === caseId)
  const titleSegment = currentPath.split('/').filter(Boolean).at(-1) || 'dashboard'
  const apiStatusTone = health.isSuccess ? 'ready' : health.isError ? 'offline' : 'checking'
  const apiStatusLabel = health.isSuccess ? 'API ready' : health.isError ? 'API offline' : 'Checking API'

  return (
    <div className={`app-shell ${mobileDrawerOpen ? 'sidebar-open' : ''} ${sidebarCollapsed ? 'sidebar-collapsed' : ''}`}>
      {mobileDrawerOpen && (
        <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileDrawerOpen(false)} />
      )}
      <aside className="sidebar" aria-label="Primary sidebar">
        <div className="sidebar-brand-row">
          <Link to="/dashboard" className="brand-lockup sidebar-brand" onClick={() => setMobileDrawerOpen(false)}>
            <span className="brand-shield"><Shield size={20} fill="currentColor" /></span>
            {!sidebarCollapsed && (
              <span><b>CyberTrace <em>AI</em></b><small>Investigation Platform</small></span>
            )}
          </Link>
          {mobileDrawerOpen && (
            <button
              type="button"
              className="icon-button mobile-drawer-close"
              aria-label="Close menu"
              onClick={() => setMobileDrawerOpen(false)}
            >
              <X size={16} />
            </button>
          )}
        </div>

        <div className="sidebar-scroll">
          {!sidebarCollapsed && <div className="nav-label">Workspace</div>}
          <nav aria-label="Main navigation" className="side-nav">
            {globalNav.slice(0, 2).map((item) => (
              <Link
                key={item.label}
                to={item.to}
                title={sidebarCollapsed ? item.label : undefined}
                aria-label={sidebarCollapsed ? item.label : undefined}
                className={activeNav(item) ? 'active' : ''}
                onClick={() => setMobileDrawerOpen(false)}
              >
                <item.icon size={17} />
                {!sidebarCollapsed && <span>{item.label}</span>}
              </Link>
            ))}
          </nav>

          {!sidebarCollapsed && (
            <div className="nav-label nav-label-row">
              <span>Investigation modules</span>
            </div>
          )}

          {!sidebarCollapsed && (
            caseOptions.length ? (
              <label className="case-selector">
                <span>Active case</span>
                <select
                  aria-label="Select active case"
                  value={caseId || ''}
                  onChange={(event) => {
                    const nextId = event.target.value
                    setPreferredCaseId(nextId)
                    window.localStorage.setItem('cybertrace.active-case', nextId)
                    setMobileDrawerOpen(false)
                    navigate(`/cases/${nextId}`)
                  }}
                >
                  {caseOptions.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.case_number} · {item.title}
                    </option>
                  ))}
                </select>
              </label>
            ) : (
              <div className="case-selector-empty">Create a case to open investigation modules.</div>
            )
          )}

          <nav aria-label="Investigation modules" className="side-nav case-side-nav">
            {globalNav.slice(2).map((item) => {
              const to = caseId ? `/cases/${caseId}${item.suffix}` : '/cases/new'
              return (
                <Link
                  key={item.label}
                  to={to}
                  className={activeNav(item) ? 'active' : ''}
                  title={caseId ? item.label : 'Create a case first'}
                  aria-label={sidebarCollapsed ? item.label : undefined}
                  onClick={() => setMobileDrawerOpen(false)}
                >
                  <item.icon size={17} />
                  {!sidebarCollapsed && <span>{item.label}</span>}
                </Link>
              )
            })}
          </nav>

          {!sidebarCollapsed && currentCase && (
            <Link to={`/cases/${caseId}`} className="sidebar-case-card" onClick={() => setMobileDrawerOpen(false)}>
              <div className="side-case-top">
                <b>{currentCase.case_number}</b>
                <StatusPill value={currentCase.status} />
              </div>
              <strong>{currentCase.title}</strong>
              <div className="side-case-progress">
                <span
                  style={{
                    width: `${currentCase.evidence_count ? Math.round(((currentCase.processed_evidence_count ?? 0) / currentCase.evidence_count) * 100) : 0}%`,
                  }}
                />
              </div>
              <small>{currentCase.processed_evidence_count || 0} of {currentCase.evidence_count} files processed</small>
            </Link>
          )}

          <div className="sidebar-bottom-nav">
            <Link
              to="/settings"
              title={sidebarCollapsed ? 'Settings' : undefined}
              className={currentPath === '/settings' ? 'active' : ''}
              onClick={() => setMobileDrawerOpen(false)}
            >
              <Settings size={17} />
              {!sidebarCollapsed && <span>Settings</span>}
            </Link>
            {!sidebarCollapsed && (
              <button
                type="button"
                onClick={() => setCommandOpen(true)}
              >
                <CircleHelp size={17} />
                <span>Command search</span>
              </button>
            )}
          </div>
        </div>

        <div className="sidebar-footer-status">
          <div className={`api-health-pill ${apiStatusTone}`} title="Polls /api/v1/health/ready">
            <span className={`readiness-dot ${apiStatusTone}`} />
            {!sidebarCollapsed && <span>{apiStatusLabel}</span>}
          </div>
        </div>

        <div className="sidebar-collapse">
          <button
            type="button"
            aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            onClick={() => setSidebarCollapsed((c) => !c)}
          >
            {sidebarCollapsed ? <PanelLeftOpen size={16} /> : <><PanelLeftClose size={16} /><span>Collapse panel</span></>}
          </button>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <button
            type="button"
            className="icon-button mobile-menu"
            aria-label="Open navigation"
            onClick={() => setMobileDrawerOpen(true)}
          >
            <Menu size={19} />
          </button>

          <div className="breadcrumbs" aria-label="Breadcrumb">
            <Link to="/dashboard">Home</Link>
            <ChevronRight size={13} />
            {isCaseWorkspace ? (
              <>
                <Link to="/cases">Cases</Link>
                <ChevronRight size={13} />
                <span>{currentCase?.case_number || 'Investigation'}</span>
              </>
            ) : (
              <span>{titleSegment.replaceAll('-', ' ')}</span>
            )}
          </div>

          <button
            type="button"
            className="global-search global-search-trigger"
            aria-label="Open global command search"
            onClick={() => setCommandOpen(true)}
          >
            <Search size={16} />
            <span>Search cases, entities, evidence…</span>
            <kbd>⌘K</kbd>
          </button>

          <div className="topbar-actions">
            <span className={`topbar-health-chip ${apiStatusTone}`} title="Live readiness from /api/v1/health/ready">
              <span className={`readiness-dot ${apiStatusTone}`} />
              <span>{apiStatusLabel}</span>
            </span>

            <button
              type="button"
              className="icon-button"
              aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
              title={`Theme: ${theme}`}
              onClick={toggleTheme}
            >
              {theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
            </button>

            <div className="popover-wrap">
              <button
                type="button"
                className="icon-button notification-button"
                aria-label="Recent activity"
                aria-expanded={notificationsOpen}
                onClick={() => {
                  setNotificationsOpen(!notificationsOpen)
                  setUserMenuOpen(false)
                }}
              >
                <Bell size={18} />
                {Boolean(dashboard.data?.recent_activity?.length) && <i />}
              </button>
              {notificationsOpen && (
                <div className="popover notification-popover">
                  <div className="popover-title">
                    <b>Recent activity</b>
                    <button type="button" onClick={() => setNotificationsOpen(false)} aria-label="Close recent activity">
                      <X size={15} />
                    </button>
                  </div>
                  {dashboard.isLoading && <small>Loading activity…</small>}
                  {dashboard.data?.recent_activity?.length ? (
                    dashboard.data.recent_activity.slice(0, 5).map((item) => (
                      <div className="notification-item" key={item.job_id}>
                        <span className={`activity-dot ${item.status.toLowerCase()}`} />
                        <div>
                          <b>{item.filename}</b>
                          <small>
                            {item.status.toLowerCase()} · {item.completed_at ? new Date(item.completed_at).toLocaleString() : 'in progress'}
                          </small>
                        </div>
                      </div>
                    ))
                  ) : (
                    !dashboard.isLoading && <small>No processing activity yet.</small>
                  )}
                </div>
              )}
            </div>

            <div className="popover-wrap">
              <button
                type="button"
                className="profile-button"
                aria-expanded={userMenuOpen}
                onClick={() => {
                  setUserMenuOpen(!userMenuOpen)
                  setNotificationsOpen(false)
                }}
              >
                <span className="avatar">IN</span>
                <span className="profile-label">
                  <b>Investigator</b>
                  <small>Cybercrime Unit</small>
                </span>
                <ChevronDown size={15} />
              </button>
              {userMenuOpen && (
                <div className="popover user-popover">
                  <div className="user-popover-info">
                    <b>Investigator</b>
                    <small>Authorized account</small>
                  </div>
                  <Link className="popover-link" to="/settings" onClick={() => setUserMenuOpen(false)}>
                    <Settings size={15} /> Settings
                  </Link>
                  <button type="button" onClick={logout}>
                    <LogOut size={15} /> Sign out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main
          className="workspace"
          onClick={() => {
            if (notificationsOpen) setNotificationsOpen(false)
            if (userMenuOpen) setUserMenuOpen(false)
          }}
        >
          <Outlet />
        </main>

        <footer className="app-footer">
          <span>CyberTrace AI <b>·</b> Evidence-backed investigation workspace</span>
          <span>All findings require investigator review · No generative AI or cross-case correlation</span>
        </footer>
      </div>

      <CommandSearchModal
        open={commandOpen}
        onClose={() => setCommandOpen(false)}
        activeCaseId={caseId}
        cases={caseOptions}
      />
    </div>
  )
}

function RouteView() {
  const [authenticated, setAuthenticated] = useState(Boolean(getToken()))
  useEffect(() => {
    const expired = () => setAuthenticated(false)
    window.addEventListener('cybertrace:session-expired', expired)
    return () => window.removeEventListener('cybertrace:session-expired', expired)
  }, [])

  return (
    <Routes>
      <Route path="/login" element={authenticated ? <Navigate to="/dashboard" replace /> : <LoginPage onLogin={() => setAuthenticated(true)} />} />
      <Route element={<RequireAuth authenticated={authenticated} />}>
        <Route element={<Layout />}>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/cases" element={<CaseListPage />} />
          <Route path="/cases/new" element={<CreateCasePage />} />
          <Route element={<CaseWorkspaceOutlet />}>
            <Route path="/cases/:caseId" element={<CaseOverviewPage />} />
            <Route path="/cases/:caseId/evidence" element={<EvidencePage />} />
            <Route path="/cases/:caseId/evidence/upload" element={<UploadPage />} />
            <Route path="/cases/:caseId/evidence/:evidenceId" element={<EvidenceViewerPage />} />
            <Route path="/cases/:caseId/evidence/:evidenceId/schema" element={<SchemasPage />} />
            <Route path="/cases/:caseId/schemas" element={<SchemasPage />} />
            <Route path="/cases/:caseId/processing" element={<ProcessingPage />} />
            <Route path="/cases/:caseId/entities" element={<EntityPage />} />
            <Route path="/cases/:caseId/entities/:entityId" element={<EntityDetailPage />} />
            <Route path="/cases/:caseId/graph" element={<GraphPage />} />
            <Route path="/cases/:caseId/timeline" element={<TimelinePage />} />
            <Route path="/cases/:caseId/patterns" element={<FindingsPage />} />
            <Route path="/cases/:caseId/copilot" element={<CopilotPage />} />
            <Route path="/cases/:caseId/reports" element={<ReportsPage />} />
            <Route path="/cases/:caseId/reports/:reportId" element={<ReportViewerPage />} />
            <Route path="/cases/:caseId/evaluation" element={<EvaluationPage />} />
          </Route>
          <Route path="/settings" element={<SettingsPage />} />
          <Route
            path="*"
            element={
              <div className="not-found">
                <h1>Page not found</h1>
                <p>This page may have moved or you may not have access to it.</p>
                <Link className="button button-primary" to="/dashboard">Return to dashboard</Link>
              </div>
            }
          />
        </Route>
      </Route>
    </Routes>
  )
}

export default function App() {
  return (
    <ThemeProvider>
      <BrowserRouter>
        <RouteView />
      </BrowserRouter>
    </ThemeProvider>
  )
}
