import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { api, getToken, setToken } from './api'

type AuthState = {
  loading: boolean
  user: any | null
  profile: any | null
  preferences: any | null
  setSession: (token: string, user?: any) => Promise<void>
  refresh: () => Promise<void>
  logout: () => void
  patchMe: (data: any) => void
}

const AuthCtx = createContext<AuthState>(null as any)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [loading, setLoading] = useState(true)
  const [user, setUser] = useState<any | null>(null)
  const [profile, setProfile] = useState<any | null>(null)
  const [preferences, setPreferences] = useState<any | null>(null)

  const refresh = useCallback(async () => {
    if (!getToken()) {
      setUser(null)
      setProfile(null)
      setPreferences(null)
      setLoading(false)
      return
    }
    try {
      const data = await api('/api/auth/me')
      setUser(data.user)
      setProfile(data.profile)
      setPreferences(data.preferences)
    } catch {
      setToken(null)
      setUser(null)
      setProfile(null)
      setPreferences(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refresh()
    const onUnauth = () => {
      setUser(null)
      setProfile(null)
      setPreferences(null)
    }
    window.addEventListener('learnsphere:unauthorized', onUnauth)
    return () => window.removeEventListener('learnsphere:unauthorized', onUnauth)
  }, [refresh])

  const setSession = useCallback(async (token: string, u?: any) => {
    setToken(token)
    if (u) setUser(u)
    setLoading(true)
    await refresh()
  }, [refresh])

  const logout = useCallback(() => {
    setToken(null)
    setUser(null)
    setProfile(null)
    setPreferences(null)
  }, [])

  const patchMe = useCallback((data: any) => {
    setUser(data.user)
    setProfile(data.profile)
    setPreferences(data.preferences)
  }, [])

  return (
    <AuthCtx.Provider value={{ loading, user, profile, preferences, setSession, refresh, logout, patchMe }}>
      {children}
    </AuthCtx.Provider>
  )
}

export function useAuth() {
  return useContext(AuthCtx)
}

export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { loading, user } = useAuth()
  const loc = useLocation()
  if (loading) return <FullLoader />
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />
  return <>{children}</>
}

export function RequireOnboarded({ children }: { children: React.ReactNode }) {
  const { loading, user, profile } = useAuth()
  const loc = useLocation()
  if (loading) return <FullLoader />
  if (!user) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />
  if (profile && !profile.onboarding_completed && loc.pathname !== '/onboarding') {
    return <Navigate to="/onboarding" replace />
  }
  return <>{children}</>
}

export function FullLoader({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="full-loader">
      <div className="spinner" aria-hidden="true" />
      <p>{label}</p>
    </div>
  )
}
