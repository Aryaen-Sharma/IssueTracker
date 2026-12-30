import React, { useEffect, useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import api from '../api'
import GitHubLink from '../components/GitHubLink'
import { useAuth } from '../context/useAuth'
import { useToast } from '../context/useToast'

// A guest is a normal new account with a random name and password, so every
// visitor gets their own sample issues and can't touch anyone else's.
const randomText = () => crypto.randomUUID().replaceAll('-', '')

const AuthPage = () => {
  const { isLoggedIn, login } = useAuth()
  const { showToast } = useToast()
  const navigate = useNavigate()

  const [mode, setMode] = useState('login') // 'login' or 'signup'
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [onBackup, setOnBackup] = useState(false)

  // Asking as soon as the page opens also wakes the server up before the form is sent.
  useEffect(() => {
    api
      .get('/auth/health')
      .then((response) => setOnBackup(response.data.database === 'backup'))
      .catch(() => {}) // if the API is down, the form shows its own error
  }, [])

  if (isLoggedIn) return <Navigate to="/" replace />

  const enter = async (username, password, { isSignup, message }) => {
    setError('')
    setLoading(true)
    try {
      await login(username, password, { isSignup })
      showToast(message, 'success')
      navigate('/')
    } catch (err) {
      setError(err.response?.data?.detail || 'Something went wrong. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  const handleSubmit = (event) => {
    event.preventDefault()
    const username = event.target.username.value
    const isSignup = mode === 'signup'
    enter(username, event.target.password.value, {
      isSignup,
      message: isSignup ? `Welcome, ${username}!` : 'Welcome back!',
    })
  }

  const enterAsGuest = () =>
    enter(`guest_${randomText().slice(0, 10)}`, randomText(), {
      isSignup: true,
      message: "You're in as a guest, with sample issues to try",
    })

  return (
    <div className="auth-screen">
      <div className="auth-card">
        <h1>Issue Tracker</h1>
        <p className="auth-subtitle">
          {mode === 'login' ? 'Log in to see your issues' : 'Create an account to get started'}
        </p>

        {onBackup && (
          <div className="alert alert-warning" role="status">
            The main database is offline, so this is running on a temporary backup. You can still sign up and try
            everything, but older accounts won't work and anything you add will be cleared later.
          </div>
        )}

        <button type="button" className="btn btn-primary btn-block" onClick={enterAsGuest} disabled={loading}>
          {loading ? 'Please wait…' : 'Try it as a guest'}
        </button>
        <p className="auth-or">or use an account</p>

        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="username">Username</label>
            <input
              id="username"
              className="input"
              name="username"
              type="text"
              placeholder="Enter username"
              autoComplete="username"
              required
            />
          </div>

          <div className="field">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              className="input"
              name="password"
              type="password"
              placeholder="Enter password"
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              minLength={4}
              required
            />
          </div>

          {error && <div className="alert alert-danger">{error}</div>}

          <button type="submit" className="btn btn-outline btn-block" style={{ marginTop: '1.25rem' }} disabled={loading}>
            {loading ? 'Please wait…' : mode === 'login' ? 'Log In' : 'Sign Up'}
          </button>
        </form>

        <div style={{ textAlign: 'center', marginTop: '1rem' }}>
          <button
            type="button"
            className="btn-link"
            onClick={() => {
              setMode(mode === 'login' ? 'signup' : 'login')
              setError('')
            }}
          >
            {mode === 'login' ? "Don't have an account? Sign up" : 'Already have an account? Log in'}
          </button>
        </div>

        <div className="auth-footer">
          <GitHubLink />
        </div>
      </div>
    </div>
  )
}

export default AuthPage
