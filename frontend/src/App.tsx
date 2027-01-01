import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import {
  BookMarked, BookOpen, Compass, Home as HomeIcon, Layers, LogOut, Plus, Sparkles, User as UserIcon, Users,
} from 'lucide-react'
import { RequireAuth, RequireOnboarded, useAuth } from './auth'
import { api } from './api'
import { Logo, ToastProvider } from './ui'
import Landing from './pages/Landing'
import { AuthCallbackPage, ForgotPage, LoginPage, RegisterPage, ResetPage } from './pages/Auth'
import Onboarding from './pages/Onboarding'
import Home from './pages/Home'
import Library, { DocumentDetail } from './pages/Library'
import Create from './pages/Create'
import Course from './pages/Course'
import Lesson from './pages/Lesson'
import Quiz from './pages/Quiz'
import Discover from './pages/Discover'
import Tutor from './pages/Tutor'
import Flashcards from './pages/Flashcards'
import Groups, { GroupDetail } from './pages/Groups'
import Profile from './pages/Profile'
import BooksHome from './pages/books/BooksHome'
import BooksBrowse from './pages/books/BooksBrowse'
import BookCategory from './pages/books/BookCategory'
import BookDetail from './pages/books/BookDetail'
import BookReader from './pages/books/BookReader'
import Bookshelf from './pages/books/Bookshelf'
import BookAdmin from './pages/books/BookAdmin'

const NAV = [
  { to: '/home', label: 'Home', icon: HomeIcon },
  { to: '/library', label: 'Library', icon: BookOpen },
  { to: '/books', label: 'Books', icon: BookMarked },
  { to: '/discover', label: 'Discover', icon: Compass },
  { to: '/tutor', label: 'Tutor', icon: Sparkles },
  { to: '/flashcards', label: 'Flashcards', icon: Layers },
  { to: '/groups', label: 'Groups', icon: Users },
  { to: '/profile', label: 'Profile', icon: UserIcon },
]

function AppShell() {
  const { user, logout } = useAuth()
  const nav = useNavigate()
  const loc = useLocation()
  const [due, setDue] = useState(0)

  useEffect(() => {
    api('/api/stats/dashboard').then((d) => setDue(d.flashcards_due || 0)).catch(() => undefined)
  }, [loc.pathname])

  const signOut = () => {
    logout()
    nav('/', { replace: true })
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link to="/home" className="brand"><Logo size={38} /><span>LearnSphere<small>Learn anything.</small></span></Link>
        <Link to="/create" className="btn btn-primary btn-block"><Plus size={18} /> Create course</Link>
        <nav className="nav-list" aria-label="Main navigation">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}>
              <n.icon size={19} />
              <span>{n.label}</span>
              {n.to === '/flashcards' && due > 0 && <span className="nav-badge">{due}</span>}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="user-chip">
            <span className="avatar">{user?.avatar_url ? <img src={user.avatar_url} alt="" /> : (user?.name || 'L').slice(0, 1).toUpperCase()}</span>
            <span style={{ minWidth: 0, flex: 1 }}>
              <strong className="clamp-2">{user?.name}</strong>
              <small>{user?.email}</small>
            </span>
          </div>
          <button className="btn btn-ghost btn-sm" onClick={signOut}><LogOut size={15} /> Sign out</button>
        </div>
      </aside>

      <main className="main">
        <Outlet />
      </main>

      <nav className="bottom-nav" aria-label="Mobile navigation">
        <NavLink to="/home" className={({ isActive }) => `bottom-item ${isActive ? 'active' : ''}`}><HomeIcon size={20} /><span>Home</span></NavLink>
        <NavLink to="/library" className={(({ isActive }) => `bottom-item ${isActive ? 'active' : ''}`)}><BookOpen size={20} /><span>Library</span></NavLink>
        <NavLink to="/books" className={(({ isActive }) => `bottom-item ${isActive ? 'active' : ''}`)}><BookMarked size={20} /><span>Books</span></NavLink>
        <Link to="/create" className="bottom-create" aria-label="Create course"><Plus size={26} /></Link>
        <NavLink to="/flashcards" className={({ isActive }) => `bottom-item ${isActive ? 'active' : ''}`}><Layers size={20} /><span>Review</span></NavLink>
        <NavLink to="/profile" className={({ isActive }) => `bottom-item ${isActive ? 'active' : ''}`}><UserIcon size={20} /><span>Profile</span></NavLink>
      </nav>
    </div>
  )
}

function NotFound() {
  return (
    <div className="empty-state" style={{ minHeight: '60vh', display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
      <div className="empty-icon">🦉</div>
      <h2>This page does not exist</h2>
      <p>Lumi looked everywhere but could not find it.</p>
      <div className="row" style={{ justifyContent: 'center' }}><Link to="/home" className="btn btn-primary">Go to dashboard</Link></div>
    </div>
  )
}

export default function App() {
  return (
    <ToastProvider>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/forgot" element={<ForgotPage />} />
        <Route path="/reset" element={<ResetPage />} />
        <Route path="/auth/callback" element={<AuthCallbackPage />} />
        <Route path="/onboarding" element={<RequireAuth><Onboarding /></RequireAuth>} />
        <Route path="/books/:id/read" element={<RequireOnboarded><BookReader /></RequireOnboarded>} />

        <Route element={<RequireOnboarded><AppShell /></RequireOnboarded>}>
          <Route path="/home" element={<Home />} />
          <Route path="/library" element={<Library />} />
          <Route path="/library/:id" element={<DocumentDetail />} />
          <Route path="/create" element={<Create />} />
          <Route path="/courses/:id" element={<Course />} />
          <Route path="/lessons/:id" element={<Lesson />} />
          <Route path="/quiz/:id" element={<Quiz />} />
          <Route path="/discover" element={<Discover />} />
          <Route path="/tutor" element={<Tutor />} />
          <Route path="/flashcards" element={<Flashcards />} />
          <Route path="/groups" element={<Groups />} />
          <Route path="/groups/:id" element={<GroupDetail />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="/books" element={<BooksHome />} />
          <Route path="/books/browse" element={<BooksBrowse />} />
          <Route path="/books/shelf" element={<Bookshelf />} />
          <Route path="/books/admin" element={<BookAdmin />} />
          <Route path="/books/category/:slug" element={<BookCategory />} />
          <Route path="/books/:id" element={<BookDetail />} />
        </Route>

        <Route path="*" element={<NotFound />} />
      </Routes>
    </ToastProvider>
  )
}
