import React, { useState } from 'react'
import { Sparkles } from 'lucide-react'
import { api } from '../api.js'
import horizontalLogo from '../assets/branding/twiggy-genie-logo-horizontal.png'

const DEFAULT_CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const DEFAULT_DIETS = ['veg', 'jain', 'eggetarian', 'nonveg']
const DEFAULT_ALLERGENS = ['peanut', 'tree_nut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish']

export default function AuthModal({ meta, onAuthenticated }) {
  const [mode, setMode] = useState('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [city, setCity] = useState('Bengaluru')
  const [diet, setDiet] = useState('veg')
  const [budget, setBudget] = useState(500)
  const [allergens, setAllergens] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const cities = meta?.cities?.length ? meta.cities : DEFAULT_CITIES
  const diets = meta?.diets?.length ? meta.diets : DEFAULT_DIETS
  const allergenList = meta?.allergens?.length ? meta.allergens : DEFAULT_ALLERGENS

  const toggleAllergen = (alg) => {
    setAllergens((prev) =>
      prev.includes(alg) ? prev.filter((x) => x !== alg) : [...prev, alg]
    )
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const data =
        mode === 'login'
          ? await api.login(email, password)
          : await api.register({
              email,
              password,
              name: name || 'Twiggy User',
              city,
              diet,
              allergens,
              default_budget: Number(budget) || 500,
            })
      onAuthenticated(data.token, data.user)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDemo = async () => {
    setError('')
    setBusy(true)
    try {
      const data = await api.demoLogin()
      onAuthenticated(data.token, data.user)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop">
      <div className="modal">
        <div className="modal-header">
          <div className="brand">
            <img
              src={horizontalLogo}
              alt="twiggy genie"
              className="brand-logo-auth"
            />
          </div>
          <span className="pill pill-red">MCP + Safe AI</span>
        </div>
        <p className="modal-sub">
          Order food with natural language across 6 Indian cities. Every allergen, diet,
          and confirmation guardrail is enforced directly in code.
        </p>

        <div className="nav-tabs" style={{ width: '100%' }}>
          <button
            type="button"
            className={`nav-tab ${mode === 'login' ? 'active' : ''}`}
            style={{ flex: 1, justifyContent: 'center' }}
            onClick={() => setMode('login')}
          >
            Log In
          </button>
          <button
            type="button"
            className={`nav-tab ${mode === 'register' ? 'active' : ''}`}
            style={{ flex: 1, justifyContent: 'center' }}
            onClick={() => setMode('register')}
          >
            Sign Up
          </button>
        </div>

        {error && <div className="error-banner">{error}</div>}

        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {mode === 'register' && (
            <div className="field">
              <label>Full name</label>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Priya Sharma"
                required
              />
            </div>
          )}

          <div className="field">
            <label>Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              required
            />
          </div>

          <div className="field">
            <label>Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="At least 4 characters"
              minLength={4}
              required
            />
          </div>

          {mode === 'register' && (
            <>
              <div className="field-row">
                <div className="field">
                  <label>City</label>
                  <select value={city} onChange={(e) => setCity(e.target.value)}>
                    {cities.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label>Diet</label>
                  <select value={diet} onChange={(e) => setDiet(e.target.value)}>
                    {diets.map((d) => (
                      <option key={d} value={d}>{d}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="field">
                <label>Default budget (₹)</label>
                <input
                  type="number"
                  min={50}
                  step={50}
                  value={budget}
                  onChange={(e) => setBudget(e.target.value)}
                />
              </div>

              <div className="field">
                <label>Allergens to strictly block</label>
                <div className="allergen-grid">
                  {allergenList.map((alg) => (
                    <button
                      key={alg}
                      type="button"
                      className={`alg-pill ${allergens.includes(alg) ? 'selected' : ''}`}
                      onClick={() => toggleAllergen(alg)}
                    >
                      {alg.replace('_', ' ')}
                    </button>
                  ))}
                </div>
              </div>
            </>
          )}

          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? 'Please wait...' : mode === 'login' ? 'Log In' : 'Create Account'}
          </button>
        </form>

        <button type="button" className="btn" onClick={handleDemo} disabled={busy}>
          <Sparkles size={15} /> Try Demo Account (Veg · No Peanut · Bengaluru)
        </button>
      </div>
    </div>
  )
}
