import React, { useEffect, useState } from 'react'
import {
  ArrowRight,
  Clock,
  MapPin,
  Plus,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Star,
} from 'lucide-react'
import { api } from '../api.js'
import {
  CATEGORY_ITEMS,
  HERO_BANNER_SOURCES,
  formatPriceBand,
  getDishImage,
  getDishImageSources,
  getRestaurantImageSources,
} from '../utils/foodImages.js'
import FoodImage from './FoodImage.jsx'
import darkLogo from '../assets/branding/twiggy-genie-logo-horizontal-dark.png'
import symbolWhite from '../assets/branding/twiggy-genie-symbol-white.svg'

export default function HomePanel({
  user,
  meta,
  suggestions,
  onNavigateExplore,
  onOpenRestaurant,
  onAskGenie,
  onAddDish,
  onChangeCity,
  onToast,
}) {
  const [searchText, setSearchText] = useState('')
  const [restaurants, setRestaurants] = useState([])
  const [loading, setLoading] = useState(true)

  const cities = meta?.cities || ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']

  useEffect(() => {
    let active = true
    const loadHome = async () => {
      setLoading(true)
      try {
        const data = await api.searchRestaurants({
          city: user.city || 'Bengaluru',
          open_only: true,
          limit: 18,
        })
        if (active) setRestaurants(data.restaurants || [])
      } catch (err) {
        if (active) onToast(err.message)
      } finally {
        if (active) setLoading(false)
      }
    }
    loadHome()
    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user.city, user.diet, JSON.stringify(user.allergens || [])])

  const submitSearch = (e) => {
    e.preventDefault()
    onNavigateExplore({ query: searchText.trim(), cuisine: '' })
  }

  // Diversify Popular Restaurants across distinct cuisines first
  const popularRestaurants = []
  const usedCuisines = new Set()
  for (const r of restaurants) {
    if (!usedCuisines.has(r.cuisine)) {
      usedCuisines.add(r.cuisine)
      popularRestaurants.push(r)
      if (popularRestaurants.length >= 6) break
    }
  }
  if (popularRestaurants.length < 6) {
    const picked = new Set(popularRestaurants.map((r) => r.id))
    for (const r of restaurants) {
      if (!picked.has(r.id)) {
        popularRestaurants.push(r)
        picked.add(r.id)
        if (popularRestaurants.length >= 6) break
      }
    }
  }

  // Best-Rated section: distinct high-rated kitchens when available
  const popularIds = new Set(popularRestaurants.map((r) => r.id))
  const byRating = [...restaurants].sort(
    (a, b) => (b.rating || 0) - (a.rating || 0) || (a.eta_minutes || 99) - (b.eta_minutes || 99)
  )
  const distinctTop = byRating.filter((r) => !popularIds.has(r.id))
  const topRatedRestaurants = (distinctTop.length >= 6 ? distinctTop : byRating).slice(0, 6)

  // Real safe dishes directly from backend matching_dishes, diversified across restaurants & photos
  const trendingDishes = []
  const seenBase = new Set()
  const seenRest = new Set()
  const seenImg = new Set()
  // Pass 1: unique restaurant + unique dish image
  for (const r of restaurants) {
    if (seenRest.has(r.id)) continue
    for (const d of r.matching_dishes || []) {
      const base = (d.name || '').split(' (')[0].trim().toLowerCase()
      const img = getDishImage(d.name, r.cuisine)
      if (seenBase.has(base) || seenImg.has(img)) continue
      seenBase.add(base)
      seenRest.add(r.id)
      seenImg.add(img)
      trendingDishes.push({ ...d, restaurantName: r.name, restaurantId: r.id, cuisine: r.cuisine })
      break
    }
    if (trendingDishes.length >= 8) break
  }
  // Pass 2: fill remaining slots with unique dish names across restaurants
  if (trendingDishes.length < 8) {
    for (const r of restaurants) {
      for (const d of r.matching_dishes || []) {
        const base = (d.name || '').split(' (')[0].trim().toLowerCase()
        if (seenBase.has(base)) continue
        seenBase.add(base)
        trendingDishes.push({ ...d, restaurantName: r.name, restaurantId: r.id, cuisine: r.cuisine })
        if (trendingDishes.length >= 8) break
      }
      if (trendingDishes.length >= 8) break
    }
  }

  const recommendedPrompts = suggestions?.suggested_prompts?.slice(0, 3) || [
    'Find vegetarian restaurants under ₹300',
    'Order something mild that arrives quickly',
    'Show top-rated South Indian dishes',
  ]

  return (
    <div className="main-column">
      {/* Hero Banner */}
      <section className="hero-banner">
        <FoodImage
          sources={HERO_BANNER_SOURCES}
          alt="Indian feast spread with biryani, masala dosa, paneer butter masala and naan"
          className="hero-bg-img"
          loading="eager"
          width={1440}
          height={810}
        />
        <div className="hero-scrim" />
        <div className="hero-content">
          <img
            src={darkLogo}
            alt="twiggy genie"
            className="brand-logo-hero"
          />
          <span className="hero-eyebrow">
            <ShieldCheck size={14} /> Allergen-safe &amp; diet-checked ordering in {user.city}
          </span>
          <h1 className="hero-title">
            Discover great food, ordered safely by <span>Genie AI</span>
          </h1>
          <p className="hero-subtitle">
            Browse 120 restaurants and 3,000 real dishes across 6 Indian cities — or just tell Genie what you crave.
          </p>

          <form className="hero-search-bar" onSubmit={submitSearch}>
            <div className="hero-city-select">
              <MapPin size={16} />
              <select
                aria-label="Select city"
                value={user.city || 'Bengaluru'}
                onChange={(e) => onChangeCity(e.target.value)}
              >
                {cities.map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
            </div>
            <div className="hero-search-input">
              <Search size={16} />
              <input
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                placeholder="Search biryani, dosa, paneer, or a restaurant..."
              />
            </div>
            <button type="submit" className="btn btn-primary">
              Search
            </button>
          </form>

          <div className="hero-actions">
            <button
              type="button"
              className="btn btn-genie"
              onClick={() => onAskGenie('')}
            >
              <Sparkles size={15} /> Ask Genie AI
            </button>
            <button
              type="button"
              className="hero-quick-chip"
              onClick={() => onNavigateExplore({ query: '', cuisine: 'Biryani' })}
            >
              Biryani
            </button>
            <button
              type="button"
              className="hero-quick-chip"
              onClick={() => onNavigateExplore({ query: '', cuisine: 'South Indian' })}
            >
              Masala Dosa
            </button>
            <button
              type="button"
              className="hero-quick-chip"
              onClick={() => onNavigateExplore({ query: '', maxPrice: '300' })}
            >
              Under ₹300
            </button>
          </div>
        </div>
      </section>

      {/* Food Categories with Real Photographs */}
      <section className="section-block">
        <div className="section-header">
          <div>
            <h2>What&apos;s on your mind?</h2>
            <p>Explore cuisines tailored safely to your {user.diet.toUpperCase()} profile</p>
          </div>
          <button
            type="button"
            className="link-btn"
            onClick={() => onNavigateExplore({ query: '', cuisine: '' })}
          >
            View all <ArrowRight size={14} />
          </button>
        </div>
        <div className="category-strip">
          {CATEGORY_ITEMS.map((cat) => (
            <button
              key={cat.id}
              type="button"
              className="category-card"
              onClick={() => onNavigateExplore({ query: '', cuisine: cat.id })}
            >
              <div className="category-img-wrap">
                <FoodImage
                  sources={cat.sources}
                  alt={cat.label}
                  fallbackCuisine={cat.id}
                  width={800}
                  height={600}
                />
              </div>
              <span className="category-label">{cat.label}</span>
            </button>
          ))}
        </div>
      </section>

      {/* Ask Genie AI Highlight Banner */}
      <section className="genie-banner">
        <div className="genie-banner-left">
          <div className="genie-avatar-lg">
            <img src={symbolWhite} alt="twiggy genie mark" className="brand-symbol-badge" />
          </div>
          <div>
            <h3>Ask Genie — Your Safe Food Assistant</h3>
            <p>
              Powered by real MCP tools{meta?.agent?.provider === 'gemini' ? ` · ${meta.agent.model}` : ''}. Respects your allergens and always previews before ordering.
            </p>
            <div className="genie-prompt-pills">
              {recommendedPrompts.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  className="chip"
                  style={{ padding: '5px 11px', fontSize: 12 }}
                  onClick={() => onAskGenie(prompt)}
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        </div>
        <button
          type="button"
          className="btn btn-genie"
          onClick={() => onAskGenie('')}
        >
          <Sparkles size={15} /> Open AI Chat
        </button>
      </section>

      {/* Popular Restaurants */}
      <section className="section-block">
        <div className="section-header">
          <div>
            <h2>Popular in {user.city}</h2>
            <p>Open restaurants matching your safety profile right now</p>
          </div>
          <button
            type="button"
            className="link-btn"
            onClick={() => onNavigateExplore({ query: '', cuisine: '' })}
          >
            See all restaurants <ArrowRight size={14} />
          </button>
        </div>

        {loading ? (
          <div className="rest-grid">
            {[1, 2, 3].map((n) => (
              <div key={n} className="skeleton" style={{ height: 270 }} />
            ))}
          </div>
        ) : popularRestaurants.length === 0 ? (
          <div className="muted-box">No open restaurants matched your current profile filters in {user.city}.</div>
        ) : (
          <div className="rest-grid">
            {popularRestaurants.map((r) => (
              <article
                key={r.id}
                className="rest-card"
                onClick={() => onOpenRestaurant(r)}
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
                    <Clock size={12} /> {r.fastest_matching_eta || r.eta_minutes} min
                  </span>
                  <span className={`rest-status-ribbon ${r.is_open ? 'open' : ''}`}>
                    {r.is_open ? 'Open' : 'Closed'}
                  </span>
                </div>
                <div className="rest-body">
                  <div className="rest-top">
                    <div className="rest-name">{r.name}</div>
                    <span className="rating-chip">
                      <Star size={11} fill="currentColor" /> {r.rating.toFixed(1)}
                    </span>
                  </div>
                  <div className="rest-meta">
                    <span>{r.cuisine} · {formatPriceBand(r.price_band)}</span>
                    <span>{r.distance_km} km</span>
                  </div>
                  {r.security_flag && (
                    <span className="sec-flag">
                      <ShieldAlert size={11} /> Safe listing verified
                    </span>
                  )}
                  <div className="rest-footer">
                    <span style={{ fontSize: 11.5, color: '#6e717c', fontWeight: 600 }}>{r.id}</span>
                    <span style={{ fontSize: 12.5, color: '#e23744', fontWeight: 700 }}>
                      View Menu →
                    </span>
                  </div>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      {/* Trending Safe Dishes */}
      {!loading && trendingDishes.length > 0 && (
        <section className="section-block">
          <div className="section-header">
            <div>
              <h2>Recommended &amp; Trending Dishes</h2>
              <p>Real prices &amp; safe picks filtered for your {user.diet.toUpperCase()} profile</p>
            </div>
          </div>
          <div className="dish-grid">
            {trendingDishes.map((d) => (
              <div key={d.id} className="trend-dish-card">
                <div className="trend-dish-img">
                  <FoodImage
                    sources={getDishImageSources(d.name, d.cuisine)}
                    alt={d.name}
                    fallbackCuisine={d.cuisine}
                    width={800}
                    height={600}
                  />
                </div>
                <div className="trend-dish-body">
                  <div className="trend-dish-title">
                    <span className={`diet-mark ${d.veg_type}`} />
                    <span>{d.name}</span>
                  </div>
                  <div className="trend-dish-sub">
                    {d.restaurantName} · ~{d.eta_minutes} min
                  </div>
                  <div className="trend-dish-foot">
                    <span className="price-tag">₹{Math.round(d.price)}</span>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => onAddDish(d.id)}
                    >
                      <Plus size={13} /> Add
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Top-Rated Restaurants */}
      {!loading && topRatedRestaurants.length > 0 && (
        <section className="section-block">
          <div className="section-header">
            <div>
              <h2>Best-Rated Near You</h2>
              <p>Highest-rated kitchens in {user.city}</p>
            </div>
          </div>
          <div className="rest-grid">
            {topRatedRestaurants.map((r) => (
              <article
                key={`top-${r.id}`}
                className="rest-card"
                onClick={() => onOpenRestaurant(r)}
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
                </div>
                <div className="rest-body">
                  <div className="rest-top">
                    <div className="rest-name">{r.name}</div>
                    <span className="rating-chip">
                      <Star size={11} fill="currentColor" /> {r.rating.toFixed(1)}
                    </span>
                  </div>
                  <div className="rest-meta">
                    <span>{r.cuisine} · {formatPriceBand(r.price_band)}</span>
                    <span>{r.city}</span>
                  </div>
                  <div className="rest-desc">{r.description}</div>
                </div>
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
