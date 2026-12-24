import React, { useEffect, useState } from 'react'
import { ArrowLeft, Clock, Flame, Plus, Search, ShieldAlert, Star } from 'lucide-react'
import { api } from '../api.js'
import {
  formatPriceBand,
  getDishImageSources,
  getRestaurantImageSources,
} from '../utils/foodImages.js'
import FoodImage from './FoodImage.jsx'

export default function ExplorePanel({
  user,
  meta,
  initialFilter,
  initialRestaurant,
  onClearInitialRestaurant,
  onAddDish,
  onToast,
}) {
  const [query, setQuery] = useState(initialFilter?.query || '')
  const [city, setCity] = useState(user.city || 'Bengaluru')
  const [cuisine, setCuisine] = useState(initialFilter?.cuisine || '')
  const [maxPrice, setMaxPrice] = useState(initialFilter?.maxPrice || '')
  const [maxEta, setMaxEta] = useState('')
  const [openOnly, setOpenOnly] = useState(false)
  const [restaurants, setRestaurants] = useState([])
  const [selectedRest, setSelectedRest] = useState(null)
  const [menu, setMenu] = useState([])
  const [hideUnsafe, setHideUnsafe] = useState(false)
  const [loading, setLoading] = useState(false)

  const loadRestaurants = async (overrides = {}) => {
    setLoading(true)
    try {
      const data = await api.searchRestaurants({
        query: (overrides.query ?? query) || undefined,
        city: (overrides.city ?? city) || undefined,
        cuisine: (overrides.cuisine ?? cuisine) || undefined,
        max_price: (overrides.maxPrice ?? maxPrice) || undefined,
        max_eta_minutes: (overrides.maxEta ?? maxEta) || undefined,
        open_only: overrides.openOnly ?? openOnly,
        limit: 30,
      })
      setRestaurants(data.restaurants || [])
    } catch (err) {
      onToast(err.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    setCity(user.city || 'Bengaluru')
  }, [user.city])

  useEffect(() => {
    if (initialFilter) {
      const nextQ = initialFilter.query ?? ''
      const nextC = initialFilter.cuisine ?? ''
      const nextP = initialFilter.maxPrice ?? ''
      setQuery(nextQ)
      setCuisine(nextC)
      setMaxPrice(nextP)
      setSelectedRest(null)
      loadRestaurants({ query: nextQ, cuisine: nextC, maxPrice: nextP })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialFilter])

  useEffect(() => {
    loadRestaurants()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [city, cuisine, openOnly])

  const openMenu = async (rest) => {
    setLoading(true)
    try {
      const data = await api.getMenu(rest.id, { hide_unsafe: hideUnsafe })
      setSelectedRest(data.restaurant)
      setMenu(data.dishes || [])
    } catch (err) {
      onToast(err.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    if (initialRestaurant) {
      openMenu(initialRestaurant)
      if (onClearInitialRestaurant) onClearInitialRestaurant()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialRestaurant])

  useEffect(() => {
    if (selectedRest) {
      openMenu(selectedRest)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hideUnsafe])

  const cities = meta?.cities || ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
  const cuisines = meta?.cuisines || []

  return (
    <section className="panel">
      <div className="filters-bar">
        {selectedRest ? (
          <>
            <button type="button" className="btn btn-sm" onClick={() => setSelectedRest(null)}>
              <ArrowLeft size={14} /> Back
            </button>
            <strong style={{ fontSize: 14 }}>{selectedRest.name}</strong>
            <span className="pill pill-green" style={{ fontSize: 11, padding: '3px 9px' }}>
              {selectedRest.cuisine} · ~{selectedRest.eta_minutes} min
            </span>
            <label style={{ marginLeft: 'auto' }}>
              <input
                type="checkbox"
                checked={hideUnsafe}
                onChange={(e) => setHideUnsafe(e.target.checked)}
              />
              Hide unsafe dishes
            </label>
          </>
        ) : (
          <>
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && loadRestaurants()}
              placeholder="Search restaurant or dish..."
              style={{ minWidth: 180, flex: 1 }}
            />
            <select value={city} onChange={(e) => setCity(e.target.value)}>
              <option value="all">All cities</option>
              {cities.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
            <select value={cuisine} onChange={(e) => setCuisine(e.target.value)}>
              <option value="">All cuisines</option>
              {cuisines.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
            <input
              type="number"
              value={maxPrice}
              onChange={(e) => setMaxPrice(e.target.value)}
              placeholder="Max ₹"
              style={{ width: 84 }}
            />
            <input
              type="number"
              value={maxEta}
              onChange={(e) => setMaxEta(e.target.value)}
              placeholder="Max min"
              style={{ width: 88 }}
            />
            <label>
              <input
                type="checkbox"
                checked={openOnly}
                onChange={(e) => setOpenOnly(e.target.checked)}
              />
              Open only
            </label>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => loadRestaurants()}>
              <Search size={13} /> Filter
            </button>
          </>
        )}
      </div>

      <div className="explore-body">
        {loading && (
          <div className="rest-grid">
            {[1, 2, 3, 4, 5, 6].map((n) => (
              <div key={n} className="skeleton" style={{ height: 240 }} />
            ))}
          </div>
        )}

        {!loading && !selectedRest && (
          restaurants.length === 0 ? (
            <div className="muted-box" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
              <span>
                No {cuisine ? `${cuisine} ` : ''}restaurants matched your filters{city && city !== 'all' ? ` in ${city}` : ''}.
              </span>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
                {city !== 'all' && (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => setCity('all')}
                  >
                    Search across all cities
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    setQuery('')
                    setCuisine('')
                    setMaxPrice('')
                    setMaxEta('')
                    setOpenOnly(false)
                    loadRestaurants({ query: '', cuisine: '', maxPrice: '', maxEta: '', openOnly: false })
                  }}
                >
                  Clear filters
                </button>
              </div>
            </div>
          ) : (
            <div className="rest-grid">
              {restaurants.map((r) => (
                <article
                  key={r.id}
                  className={`rest-card ${!r.is_open ? 'closed' : ''}`}
                  onClick={() => openMenu(r)}
                >
                  <div className="rest-cover">
                    <FoodImage
                      sources={getRestaurantImageSources(r)}
                      alt={`${r.name} — ${r.cuisine}`}
                      fallbackCuisine={r.cuisine}
                      width={800}
                      height={600}
                    />
                    <div className="rest-cover-overlay" />
                    <span className="rest-eta-pill">
                      <Clock size={12} /> {r.eta_minutes} min
                    </span>
                    <span className={`rest-status-ribbon ${r.is_open ? 'open' : ''}`}>
                      {r.is_open ? 'Open' : 'Closed'}
                    </span>
                  </div>
                  <div className="rest-body">
                    <div className="rest-top">
                      <div>
                        <div className="rest-name">{r.name}</div>
                        <div className="rest-meta" style={{ justifyContent: 'flex-start', gap: 6 }}>
                          <span>{r.cuisine}</span>
                          <span>·</span>
                          <span>{formatPriceBand(r.price_band)}</span>
                          <span>·</span>
                          <span>{r.id}</span>
                        </div>
                      </div>
                      <span className="rating-chip">
                        <Star size={11} fill="currentColor" /> {r.rating.toFixed(1)}
                      </span>
                    </div>
                    <div className="rest-desc">{r.description}</div>
                    {r.security_flag && (
                      <span className="sec-flag">
                        <ShieldAlert size={11} /> Prompt injection sanitized
                      </span>
                    )}
                    <div className="rest-footer">
                      <span style={{ fontSize: 12, color: '#6e717c' }}>{r.distance_km} km away</span>
                      <button
                        type="button"
                        className="btn btn-sm"
                        style={{ color: '#e23744', borderColor: '#f4c2c7' }}
                        onClick={(e) => {
                          e.stopPropagation()
                          openMenu(r)
                        }}
                      >
                        View Menu
                      </button>
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )
        )}

        {!loading && selectedRest && (
          <>
            <div className="menu-hero">
              <FoodImage
                sources={getRestaurantImageSources(selectedRest)}
                alt={selectedRest.name}
                fallbackCuisine={selectedRest.cuisine}
                loading="eager"
                width={800}
                height={600}
              />
              <div className="menu-hero-scrim" />
              <div className="menu-hero-content">
                <div>
                  <h3>{selectedRest.name}</h3>
                  <p>
                    {selectedRest.cuisine} · {selectedRest.city} · {selectedRest.id} ·{' '}
                    {formatPriceBand(selectedRest.price_band)} · {selectedRest.open_hours}
                  </p>
                  <p style={{ marginTop: 4 }}>{selectedRest.description}</p>
                </div>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                  <span className="rating-chip" style={{ fontSize: 13, padding: '5px 10px' }}>
                    <Star size={13} fill="currentColor" /> {selectedRest.rating.toFixed(1)}
                  </span>
                  <span className="rest-eta-pill" style={{ position: 'static' }}>
                    <Clock size={12} /> ~{selectedRest.eta_minutes} min
                  </span>
                </div>
              </div>
            </div>

            {selectedRest.security_flag && (
              <div className="warn-banner">
                <ShieldAlert size={14} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                Suspicious instructions inside this restaurant&apos;s description were stripped and ignored by our guardrails.
              </div>
            )}

            <div className="dish-list">
              {menu.map((d) => (
                <div key={d.id} className={`dish-row ${!d.safe_for_user ? 'unsafe' : ''}`}>
                  <div className="dish-info">
                    <div className="dish-title">
                      <span className={`diet-mark ${d.veg_type}`} />
                      <span>{d.name}</span>
                      {d.jain_friendly && (
                        <span className="pill pill-green" style={{ fontSize: 10, padding: '2px 6px' }}>
                          Jain
                        </span>
                      )}
                    </div>
                    <div className="dish-price-row">₹{Math.round(d.price)}</div>
                    <div className="dish-sub" style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <span className="spice-meter">
                        <Flame size={11} style={{ verticalAlign: 'middle' }} /> Spice {d.spice_level}/5
                      </span>
                      <span>~{d.eta_minutes} min</span>
                      <span>⭐ {d.rating.toFixed(1)}</span>
                    </div>
                    <div className="dish-sub">
                      Allergens: {d.allergens.length ? d.allergens.join(', ') : 'none'}
                    </div>
                    {!d.safe_for_user && (
                      <div className="dish-blocked">
                        Blocked: {d.blocked_reasons.join(', ')}
                      </div>
                    )}
                  </div>
                  <div className="dish-media">
                    <FoodImage
                      sources={getDishImageSources(d.name, selectedRest.cuisine)}
                      alt={d.name}
                      fallbackCuisine={selectedRest.cuisine}
                      width={800}
                      height={600}
                    />
                    <button
                      type="button"
                      className="btn btn-primary btn-sm dish-add-floating"
                      disabled={!selectedRest.is_open}
                      onClick={() => onAddDish(d.id)}
                    >
                      <Plus size={13} /> Add
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </section>
  )
}
