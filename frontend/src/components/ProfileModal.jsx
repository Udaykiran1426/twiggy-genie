import React, { useState } from 'react'
import { Copy, LogOut, X } from 'lucide-react'
import { api, getToken } from '../api.js'

const DEFAULT_CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const DEFAULT_DIETS = ['veg', 'jain', 'eggetarian', 'nonveg']
const DEFAULT_ALLERGENS = ['peanut', 'tree_nut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish']

export default function ProfileModal({ user, meta, onClose, onSaved, onLogout, onToast }) {
  const [name, setName] = useState(user.name || '')
  const [city, setCity] = useState(user.city || 'Bengaluru')
  const [address, setAddress] = useState(user.address || '')
  const [diet, setDiet] = useState(user.diet || 'veg')
  const [budget, setBudget] = useState(user.default_budget || 500)
  const [allergens, setAllergens] = useState(user.allergens || [])
  const [busy, setBusy] = useState(false)

  const cities = meta?.cities?.length ? meta.cities : DEFAULT_CITIES
  const diets = meta?.diets?.length ? meta.diets : DEFAULT_DIETS
  const allergenList = meta?.allergens?.length ? meta.allergens : DEFAULT_ALLERGENS
  const token = getToken()

  const toggleAllergen = (alg) => {
    setAllergens((prev) =>
      prev.includes(alg) ? prev.filter((x) => x !== alg) : [...prev, alg]
    )
  }

  const handleSave = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const data = await api.updateProfile({
        name,
        city,
        address,
        diet,
        allergens,
        default_budget: Number(budget) || 500,
      })
      onSaved(data.user)
      onToast('Profile saved!')
      onClose()
    } catch (err) {
      onToast(err.message)
    } finally {
      setBusy(false)
    }
  }

  const copyToken = async () => {
    try {
      await navigator.clipboard.writeText(token)
      onToast('MCP bearer token copied!')
    } catch {
      onToast('Could not copy automatically — select the token manually.')
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h2>Profile &amp; Safety Rules</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <form onSubmit={handleSave} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div className="field">
            <label>Name</label>
            <input value={name} onChange={(e) => setName(e.target.value)} required />
          </div>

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
              <label>Diet (enforced in code)</label>
              <select value={diet} onChange={(e) => setDiet(e.target.value)}>
                {diets.map((d) => (
                  <option key={d} value={d}>{d}</option>
                ))}
              </select>
            </div>
          </div>

          <div className="field">
            <label>Delivery address</label>
            <input value={address} onChange={(e) => setAddress(e.target.value)} required />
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
            <label>Blocked allergens</label>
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

          <div className="field">
            <label>Your MCP Bearer Token (for `/mcp` clients)</label>
            <div className="token-box">
              <span>{token}</span>
              <button type="button" className="btn btn-sm" onClick={copyToken}>
                <Copy size={13} /> Copy
              </button>
            </div>
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10 }}>
            <button type="button" className="btn btn-danger" onClick={onLogout}>
              <LogOut size={14} /> Log Out
            </button>
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? 'Saving...' : 'Save Profile'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
