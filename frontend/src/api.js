const TOKEN_KEY = 'twiggy_genie_token'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token)
  else localStorage.removeItem(TOKEN_KEY)
}

async function request(path, options = {}) {
  const token = getToken()
  const headers = {
    ...(options.body ? { 'Content-Type': 'application/json' } : {}),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(options.headers || {}),
  }
  const resp = await fetch(path, { ...options, headers })
  let data = null
  const text = await resp.text()
  try {
    data = text ? JSON.parse(text) : {}
  } catch {
    data = { message: text || 'Unexpected response' }
  }
  if (!resp.ok) {
    const err = new Error(data.message || data.detail || `Request failed (${resp.status})`)
    err.status = resp.status
    err.code = data.error_code
    err.details = data.details
    throw err
  }
  return data
}

export const api = {
  health: () => request('/api/health'),
  meta: () => request('/api/meta'),
  login: (email, password) =>
    request('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  register: (payload) =>
    request('/api/auth/register', { method: 'POST', body: JSON.stringify(payload) }),
  demoLogin: () => request('/api/auth/demo', { method: 'POST' }),
  getProfile: () => request('/api/profile'),
  updateProfile: (payload) =>
    request('/api/profile', { method: 'PATCH', body: JSON.stringify(payload) }),
  searchRestaurants: (params = {}) => {
    const qs = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== '' && v !== null && v !== undefined) qs.set(k, String(v))
    })
    return request(`/api/restaurants?${qs.toString()}`)
  },
  getMenu: (restaurantId, params = {}) => {
    const qs = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== '' && v !== null && v !== undefined) qs.set(k, String(v))
    })
    return request(`/api/restaurants/${encodeURIComponent(restaurantId)}/menu?${qs.toString()}`)
  },
  getCart: () => request('/api/cart'),
  addToCart: (dishId, quantity = 1, replaceCart = false) =>
    request('/api/cart/items', {
      method: 'POST',
      body: JSON.stringify({ dish_id: dishId, quantity, replace_cart: replaceCart }),
    }),
  updateCartItem: (dishId, quantity) =>
    request(`/api/cart/items/${encodeURIComponent(dishId)}`, {
      method: 'PATCH',
      body: JSON.stringify({ quantity }),
    }),
  removeCartItem: (dishId) =>
    request(`/api/cart/items/${encodeURIComponent(dishId)}`, { method: 'DELETE' }),
  clearCart: () => request('/api/cart', { method: 'DELETE' }),
  previewOrder: (note = null) =>
    request('/api/orders/preview', { method: 'POST', body: JSON.stringify({ note }) }),
  placeOrder: (confirmationId, confirmHighValue = false) =>
    request('/api/orders', {
      method: 'POST',
      body: JSON.stringify({
        confirmation_id: confirmationId,
        confirm_high_value: confirmHighValue,
      }),
    }),
  listOrders: () => request('/api/orders'),
  trackOrder: (orderId) => request(`/api/orders/${encodeURIComponent(orderId)}`),
  advanceOrder: (orderId) =>
    request(`/api/orders/${encodeURIComponent(orderId)}/advance`, { method: 'POST' }),
  cancelOrder: (orderId, reason = 'Cancelled by user') =>
    request(`/api/orders/${encodeURIComponent(orderId)}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),
  suggestions: () => request('/api/suggestions'),
  chatHistory: (sessionId = 'default') =>
    request(`/api/chat/history?session_id=${encodeURIComponent(sessionId)}`),
  clearChat: (sessionId = 'default') =>
    request(`/api/chat/history?session_id=${encodeURIComponent(sessionId)}`, { method: 'DELETE' }),
}

export async function streamChat(message, onEvent, sessionId = 'default') {
  const token = getToken()
  const resp = await fetch('/api/chat', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ message, session_id: sessionId }),
  })
  if (!resp.ok || !resp.body) {
    let msg = `Chat error (${resp.status})`
    try {
      const data = await resp.json()
      msg = data.detail || data.message || msg
    } catch {
      // ignore
    }
    throw new Error(msg)
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const chunks = buffer.split('\n\n')
    buffer = chunks.pop() || ''
    for (const chunk of chunks) {
      const dataLine = chunk
        .split('\n')
        .find((line) => line.startsWith('data:'))
      if (!dataLine) continue
      const raw = dataLine.slice(5).trim()
      if (!raw) continue
      try {
        onEvent(JSON.parse(raw))
      } catch {
        // ignore malformed chunk
      }
    }
  }
}

export async function subscribeOrderStream(orderId, { onUpdate, onEnd, onError, signal } = {}) {
  const token = getToken()
  const resp = await fetch(`/api/orders/${encodeURIComponent(orderId)}/stream`, {
    method: 'GET',
    headers: {
      Accept: 'text/event-stream',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    signal,
  })
  if (!resp.ok || !resp.body) {
    const err = new Error(`Order stream failed (${resp.status})`)
    err.status = resp.status
    if (onError) onError(err)
    throw err
  }
  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const chunks = buffer.split('\n\n')
    buffer = chunks.pop() || ''
    for (const chunk of chunks) {
      const lines = chunk.split('\n')
      const eventLine = lines.find((line) => line.startsWith('event:'))
      const dataLine = lines.find((line) => line.startsWith('data:'))
      if (!dataLine) continue
      const evType = eventLine ? eventLine.slice(6).trim() : 'message'
      const raw = dataLine.slice(5).trim()
      if (!raw) continue
      try {
        const parsed = JSON.parse(raw)
        if (evType === 'end') {
          if (onEnd) onEnd(parsed)
          return
        }
        if (onUpdate) onUpdate(parsed)
      } catch {
        // ignore malformed chunk
      }
    }
  }
}
