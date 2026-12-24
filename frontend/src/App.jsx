import React, { useEffect, useRef, useState } from 'react'
import { Compass, Home, MessageSquare, ShoppingCart, Sparkles, User } from 'lucide-react'
import { api, getToken, setToken, streamChat, subscribeOrderStream } from './api.js'
import AuthModal from './components/AuthModal.jsx'
import ChatPanel from './components/ChatPanel.jsx'
import ExplorePanel from './components/ExplorePanel.jsx'
import HomePanel from './components/HomePanel.jsx'
import ProfileModal from './components/ProfileModal.jsx'
import SidePanel from './components/SidePanel.jsx'
import compactLogo from './assets/branding/twiggy-genie-logo-compact.png'
import appIconSvg from './assets/branding/twiggy-genie-app-icon.svg'
import horizontalLogo from './assets/branding/twiggy-genie-logo-horizontal.png'

export default function App() {
  const [meta, setMeta] = useState(null)
  const [user, setUser] = useState(null)
  const [loadingAuth, setLoadingAuth] = useState(true)
  const [mainTab, setMainTab] = useState('home')
  const [sideTab, setSideTab] = useState('cart')
  const [showProfile, setShowProfile] = useState(false)
  const [exploreFilter, setExploreFilter] = useState(null)
  const [exploreRestaurant, setExploreRestaurant] = useState(null)

  const [cart, setCart] = useState(null)
  const [orders, setOrders] = useState([])
  const [suggestions, setSuggestions] = useState(null)
  const [messages, setMessages] = useState([])
  const [streaming, setStreaming] = useState(false)
  const [pendingPreview, setPendingPreview] = useState(null)
  const [toast, setToast] = useState('')
  const orderStreamsRef = useRef(new Map())
  const retryTimersRef = useRef(new Map())
  const sideRef = useRef(null)

  const showToast = (msg) => {
    setToast(msg)
    window.clearTimeout(window.__twiggyToast)
    window.__twiggyToast = window.setTimeout(() => setToast(''), 3200)
  }

  const refreshAll = async () => {
    try {
      const [c, o, s, h] = await Promise.all([
        api.getCart(),
        api.listOrders(),
        api.suggestions(),
        api.chatHistory(),
      ])
      setCart(c)
      setOrders(o.orders || [])
      setSuggestions(s)
      setMessages(
        (h.messages || []).map((m, i) => ({
          id: `hist-${i}`,
          role: m.role,
          content: m.content,
          tool_calls: m.tool_calls || [],
        }))
      )
    } catch (err) {
      if (err.status === 401) {
        setToken('')
        setUser(null)
      }
    }
  }

  useEffect(() => {
    const boot = async () => {
      try {
        const m = await api.meta()
        setMeta(m)
      } catch {
        // ignore
      }
      if (!getToken()) {
        setLoadingAuth(false)
        return
      }
      try {
        const p = await api.getProfile()
        setUser(p.user)
        await refreshAll()
      } catch {
        setToken('')
      } finally {
        setLoadingAuth(false)
      }
    }
    boot()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Real-time SSE live order tracking (deduplicated per active order_id, bounded reconnect backoff, clean abort)
  const activeOrderIdsKey = orders
    .filter((o) => !['DELIVERED', 'CANCELLED'].includes(o.status))
    .map((o) => o.order_id)
    .sort()
    .join(',')

  useEffect(() => {
    const streams = orderStreamsRef.current
    const timers = retryTimersRef.current

    const closeAll = () => {
      streams.forEach((ctrl) => ctrl.abort())
      streams.clear()
      timers.forEach((tid) => window.clearTimeout(tid))
      timers.clear()
    }

    if (!user || sideTab !== 'orders' || !activeOrderIdsKey) {
      closeAll()
      return closeAll
    }

    const activeIds = new Set(activeOrderIdsKey.split(',').filter(Boolean))

    streams.forEach((ctrl, oid) => {
      if (!activeIds.has(oid)) {
        ctrl.abort()
        streams.delete(oid)
      }
    })
    timers.forEach((tid, oid) => {
      if (!activeIds.has(oid)) {
        window.clearTimeout(tid)
        timers.delete(oid)
      }
    })

    const connect = (orderId, attempt = 0) => {
      if (streams.has(orderId)) return
      const ctrl = new AbortController()
      streams.set(orderId, ctrl)
      subscribeOrderStream(orderId, {
        signal: ctrl.signal,
        onUpdate: (updatedOrder) => {
          setOrders((prev) =>
            prev.map((o) => (o.order_id === updatedOrder.order_id ? updatedOrder : o))
          )
        },
        onEnd: () => {
          streams.delete(orderId)
        },
        onError: () => {
          // handled in catch
        },
      }).catch((err) => {
        streams.delete(orderId)
        if (ctrl.signal.aborted || err?.name === 'AbortError') return
        if (err?.status === 401 || err?.status === 404) return
        if (attempt < 3) {
          const delay = 2000 * (attempt + 1)
          const tid = window.setTimeout(() => {
            timers.delete(orderId)
            connect(orderId, attempt + 1)
          }, delay)
          timers.set(orderId, tid)
        }
      })
    }

    activeIds.forEach((oid) => connect(oid, 0))
    return closeAll
  }, [user, sideTab, activeOrderIdsKey])

  const handleAuthenticated = async (token, loggedInUser) => {
    setToken(token)
    setUser(loggedInUser)
    setMainTab('home')
    await refreshAll()
    showToast(`Welcome, ${loggedInUser.name}!`)
  }

  const handleLogout = () => {
    setToken('')
    setUser(null)
    setCart(null)
    setOrders([])
    setMessages([])
    setPendingPreview(null)
    setExploreFilter(null)
    setExploreRestaurant(null)
    setSideTab('cart')
    setShowProfile(false)
    setMainTab('home')
  }

  const handleChangeCity = async (newCity) => {
    if (!user || newCity === user.city) return
    try {
      const data = await api.updateProfile({ city: newCity })
      setUser(data.user)
      showToast(`Switched location to ${newCity}`)
    } catch (err) {
      showToast(err.message)
    }
  }

  const handleNavigateExplore = (filter) => {
    setExploreRestaurant(null)
    setExploreFilter({ ...filter, _ts: Date.now() })
    setMainTab('explore')
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const handleOpenRestaurant = (rest) => {
    setExploreRestaurant(rest)
    setMainTab('explore')
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const handleAskGenie = (promptText) => {
    setMainTab('chat')
    window.scrollTo({ top: 0, behavior: 'smooth' })
    if (promptText && !streaming) {
      window.setTimeout(() => handleSendChat(promptText), 80)
    }
  }

  const handleSendChat = async (text) => {
    if (streaming) return
    const userMsg = { id: `u-${Date.now()}`, role: 'user', content: text, tool_calls: [] }
    const assistantId = `a-${Date.now() + 1}`
    const assistantMsg = { id: assistantId, role: 'assistant', content: '', tool_calls: [], preview: null }
    setMessages((prev) => [...prev, userMsg, assistantMsg])
    setStreaming(true)

    try {
      await streamChat(text, (ev) => {
        if (ev.type === 'tool_call') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId
                ? {
                    ...m,
                    tool_calls: [
                      ...m.tool_calls,
                      { name: ev.name, arguments: ev.arguments, summary: 'Running...', error: false },
                    ],
                  }
                : m
            )
          )
        } else if (ev.type === 'tool_result') {
          setMessages((prev) =>
            prev.map((m) => {
              if (m.id !== assistantId) return m
              const updated = [...m.tool_calls]
              const idx = updated.findIndex(
                (t) => t.name === ev.record.name && t.summary === 'Running...'
              )
              if (idx >= 0) updated[idx] = ev.record
              else updated.push(ev.record)
              return { ...m, tool_calls: updated }
            })
          )
        } else if (ev.type === 'token') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, content: m.content + ev.text } : m
            )
          )
        } else if (ev.type === 'preview') {
          setPendingPreview(ev.preview)
          setMessages((prev) =>
            prev.map((m) => (m.id === assistantId ? { ...m, preview: ev.preview } : m))
          )
        } else if (ev.type === 'cart') {
          setCart(ev.cart)
          if (!ev.cart?.item_count) setPendingPreview(null)
        } else if (ev.type === 'order') {
          setPendingPreview(null)
          setSideTab('orders')
          api.listOrders().then((o) => setOrders(o.orders || [])).catch(() => {})
        } else if (ev.type === 'done') {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantId ? { ...m, content: ev.reply || m.content } : m
            )
          )
          if (ev.cart) {
            setCart(ev.cart)
            if (!ev.cart.item_count) setPendingPreview(null)
          }
          if (ev.preview) setPendingPreview(ev.preview)
        } else if (ev.type === 'error') {
          showToast(ev.message || 'Chat error')
        }
      })
    } catch (err) {
      showToast(err.message)
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId ? { ...m, content: `Error: ${err.message}` } : m
        )
      )
    } finally {
      setStreaming(false)
    }
  }

  const handleClearChat = async () => {
    try {
      await api.clearChat()
      setMessages([])
      showToast('Chat cleared')
    } catch (err) {
      showToast(err.message)
    }
  }

  const handleAddDish = async (dishId) => {
    try {
      const data = await api.addToCart(dishId, 1, false)
      setCart(data.cart)
      setPendingPreview(null)
      setSideTab('cart')
      showToast(`Added ${data.added.name} to cart!`)
    } catch (err) {
      if (err.code === 'MULTIPLE_RESTAURANTS') {
        const replace = window.confirm(`${err.message}\n\nReplace your current cart?`)
        if (replace) {
          const data = await api.addToCart(dishId, 1, true)
          setCart(data.cart)
          setPendingPreview(null)
          setSideTab('cart')
          showToast(`Switched cart to ${data.added.name}`)
        }
      } else {
        showToast(err.message)
      }
    }
  }

  const handleUpdateQty = async (dishId, qty) => {
    try {
      const updated = await api.updateCartItem(dishId, qty)
      setCart(updated)
      setPendingPreview(null)
    } catch (err) {
      showToast(err.message)
    }
  }

  const handleClearCart = async () => {
    try {
      const updated = await api.clearCart()
      setCart(updated)
      setPendingPreview(null)
      showToast('Cart cleared')
    } catch (err) {
      showToast(err.message)
    }
  }

  const handlePreviewOrder = async () => {
    try {
      const prev = await api.previewOrder()
      setPendingPreview(prev)
      showToast(`Preview ready: ${prev.confirmation_id}`)
    } catch (err) {
      showToast(err.message)
    }
  }

  const handlePlaceOrder = async (confirmationId, confirmHighValue) => {
    try {
      const order = await api.placeOrder(confirmationId, confirmHighValue)
      setPendingPreview(null)
      const [c, o] = await Promise.all([api.getCart(), api.listOrders()])
      setCart(c)
      setOrders(o.orders || [])
      setSideTab('orders')
      showToast(`Order ${order.order_id} placed!`)
    } catch (err) {
      showToast(err.message)
    }
  }

  const handleAdvanceOrder = async (orderId) => {
    try {
      await api.advanceOrder(orderId)
      const o = await api.listOrders()
      setOrders(o.orders || [])
    } catch (err) {
      showToast(err.message)
    }
  }

  const handleCancelOrder = async (orderId) => {
    try {
      await api.cancelOrder(orderId)
      const o = await api.listOrders()
      setOrders(o.orders || [])
      showToast(`Order ${orderId} cancelled`)
    } catch (err) {
      showToast(err.message)
    }
  }

  const scrollToCart = () => {
    setSideTab('cart')
    sideRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  if (loadingAuth) {
    return (
      <div className="brand-splash" role="status" aria-live="polite">
        <div className="brand-splash-card">
          <img
            src={appIconSvg}
            alt="twiggy genie app icon"
            className="brand-splash-icon"
          />
          <img
            src={horizontalLogo}
            alt="twiggy genie"
            className="brand-splash-wordmark"
          />
          <div className="brand-splash-bar">
            <span />
          </div>
          <p className="brand-splash-text">Preparing your safe food experience...</p>
        </div>
      </div>
    )
  }

  return (
    <>
      {!user && <AuthModal meta={meta} onAuthenticated={handleAuthenticated} />}

      <header className="topbar">
        <div className="topbar-inner">
          <button
            type="button"
            className="brand"
            onClick={() => setMainTab('home')}
            aria-label="twiggy genie Home"
          >
            <img
              src={compactLogo}
              alt="twiggy genie"
              className="brand-logo-compact"
            />
          </button>

          <nav className="nav-tabs">
            <button
              type="button"
              className={`nav-tab ${mainTab === 'home' ? 'active' : ''}`}
              onClick={() => setMainTab('home')}
            >
              <Home size={14} /> Home
            </button>
            <button
              type="button"
              className={`nav-tab ${mainTab === 'explore' ? 'active' : ''}`}
              onClick={() => setMainTab('explore')}
            >
              <Compass size={14} /> Explore
            </button>
            <button
              type="button"
              className={`nav-tab genie-tab ${mainTab === 'chat' ? 'active' : ''}`}
              onClick={() => setMainTab('chat')}
            >
              <Sparkles size={14} /> AI Chat
            </button>
          </nav>

          <div className="topbar-right">
            {user && (
              <>
                <span className="pill pill-green">{user.diet.toUpperCase()}</span>
                {user.allergens?.length > 0 && (
                  <span className="pill pill-amber">No {user.allergens.join(', ')}</span>
                )}
                <button type="button" className="btn btn-sm" onClick={() => setShowProfile(true)}>
                  <User size={14} /> {user.city}
                </button>
              </>
            )}
          </div>
        </div>
      </header>

      {user && (
        <main className="app-shell">
          {mainTab === 'home' && (
            <HomePanel
              user={user}
              meta={meta}
              suggestions={suggestions}
              onNavigateExplore={handleNavigateExplore}
              onOpenRestaurant={handleOpenRestaurant}
              onAskGenie={handleAskGenie}
              onAddDish={handleAddDish}
              onChangeCity={handleChangeCity}
              onToast={showToast}
            />
          )}

          {mainTab === 'explore' && (
            <ExplorePanel
              user={user}
              meta={meta}
              initialFilter={exploreFilter}
              initialRestaurant={exploreRestaurant}
              onClearInitialRestaurant={() => setExploreRestaurant(null)}
              onAddDish={handleAddDish}
              onToast={showToast}
            />
          )}

          {mainTab === 'chat' && (
            <ChatPanel
              messages={messages}
              streaming={streaming}
              suggestions={suggestions}
              agentInfo={meta?.agent}
              onSend={handleSendChat}
              onClear={handleClearChat}
              onConfirmPreview={(prev) =>
                handlePlaceOrder(prev.confirmation_id, Boolean(prev.requires_high_value_confirmation))
              }
            />
          )}

          <div ref={sideRef}>
            <SidePanel
              sideTab={sideTab}
              setSideTab={setSideTab}
              cart={cart}
              orders={orders}
              pendingPreview={pendingPreview}
              onUpdateQty={handleUpdateQty}
              onClearCart={handleClearCart}
              onPreviewOrder={handlePreviewOrder}
              onPlaceOrder={handlePlaceOrder}
              onAdvanceOrder={handleAdvanceOrder}
              onCancelOrder={handleCancelOrder}
            />
          </div>
        </main>
      )}

      {user && (
        <nav className="mobile-bottom-nav" aria-label="Mobile navigation">
          <button
            type="button"
            className={`mobile-nav-btn ${mainTab === 'home' ? 'active' : ''}`}
            onClick={() => setMainTab('home')}
          >
            <Home size={18} />
            <span>Home</span>
          </button>
          <button
            type="button"
            className={`mobile-nav-btn ${mainTab === 'explore' ? 'active' : ''}`}
            onClick={() => setMainTab('explore')}
          >
            <Compass size={18} />
            <span>Explore</span>
          </button>
          <button
            type="button"
            className={`mobile-nav-btn ${mainTab === 'chat' ? 'active' : ''}`}
            onClick={() => setMainTab('chat')}
          >
            <MessageSquare size={18} />
            <span>Genie AI</span>
          </button>
          <button
            type="button"
            className="mobile-nav-btn"
            onClick={scrollToCart}
          >
            <ShoppingCart size={18} />
            <span>Cart ({cart?.item_count || 0})</span>
          </button>
        </nav>
      )}

      {showProfile && user && (
        <ProfileModal
          user={user}
          meta={meta}
          onClose={() => setShowProfile(false)}
          onSaved={(updatedUser) => {
            setUser(updatedUser)
            refreshAll()
          }}
          onLogout={handleLogout}
          onToast={showToast}
        />
      )}

      {toast && <div className="toast">{toast}</div>}
    </>
  )
}
