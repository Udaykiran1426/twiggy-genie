import React, { useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  FastForward,
  Package,
  ShoppingCart,
  Trash2,
  XCircle,
} from 'lucide-react'
import { getDishImageSources } from '../utils/foodImages.js'
import FoodImage from './FoodImage.jsx'

const LIFECYCLE = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED']

export default function SidePanel({
  sideTab,
  setSideTab,
  cart,
  orders,
  pendingPreview,
  onUpdateQty,
  onClearCart,
  onPreviewOrder,
  onPlaceOrder,
  onAdvanceOrder,
  onCancelOrder,
}) {
  const [busy, setBusy] = useState(false)

  const handlePreview = async () => {
    setBusy(true)
    try {
      await onPreviewOrder()
    } finally {
      setBusy(false)
    }
  }

  const handlePlace = async () => {
    if (!pendingPreview) return
    setBusy(true)
    try {
      await onPlaceOrder(
        pendingPreview.confirmation_id,
        Boolean(pendingPreview.requires_high_value_confirmation)
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <aside className="panel side-panel">
      <div className="side-tabs">
        <button
          type="button"
          className={`side-tab ${sideTab === 'cart' ? 'active' : ''}`}
          onClick={() => setSideTab('cart')}
        >
          <ShoppingCart size={14} /> Cart ({cart?.item_count || 0})
        </button>
        <button
          type="button"
          className={`side-tab ${sideTab === 'orders' ? 'active' : ''}`}
          onClick={() => setSideTab('orders')}
        >
          <Package size={14} /> Orders ({orders?.length || 0})
        </button>
      </div>

      {sideTab === 'cart' ? (
        <>
          <div className="side-body">
            {!cart?.items?.length ? (
              <div className="muted-box">
                Your cart is empty. Browse delicious dishes on Home/Explore or ask Genie to pick a safe meal!
              </div>
            ) : (
              <>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                  <div style={{ minWidth: 0 }}>
                    <strong style={{ fontSize: 14 }}>{cart.restaurant?.name}</strong>
                    <div className="cart-item-meta">
                      {cart.restaurant?.cuisine} · ~{cart.eta_minutes} min
                    </div>
                  </div>
                  <button type="button" className="btn btn-sm" onClick={onClearCart}>
                    <Trash2 size={12} /> Clear
                  </button>
                </div>

                {cart.items.map((item) => (
                  <div key={item.dish_id} className="cart-item">
                    <FoodImage
                      sources={getDishImageSources(item.name, cart.restaurant?.cuisine)}
                      alt={item.name}
                      className="cart-thumb"
                      fallbackCuisine={cart.restaurant?.cuisine}
                      width={800}
                      height={600}
                    />
                    <div className="cart-item-info">
                      <div className="cart-item-name">{item.name}</div>
                      <div className="cart-item-meta">
                        ₹{Math.round(item.unit_price)} × {item.quantity} ={' '}
                        <strong>₹{Math.round(item.line_total)}</strong>
                      </div>
                    </div>
                    <div className="qty-ctrl">
                      <button
                        type="button"
                        onClick={() => onUpdateQty(item.dish_id, item.quantity - 1)}
                      >
                        −
                      </button>
                      <span style={{ fontSize: 12.5, fontWeight: 700 }}>{item.quantity}</span>
                      <button
                        type="button"
                        onClick={() => onUpdateQty(item.dish_id, item.quantity + 1)}
                      >
                        +
                      </button>
                    </div>
                  </div>
                ))}
              </>
            )}
          </div>

          {cart?.items?.length > 0 && (
            <div className="cart-summary">
              <div className="sum-row">
                <span>Subtotal</span>
                <span>₹{Math.round(cart.subtotal)}</span>
              </div>
              <div className="sum-row">
                <span>Delivery fee</span>
                <span style={{ color: '#0f8a43', fontWeight: 700 }}>FREE</span>
              </div>
              <div className="sum-row total">
                <span>To Pay</span>
                <span>₹{Math.round(cart.total)}</span>
              </div>

              {cart.requires_high_value_confirmation && (
                <div className="warn-banner">
                  <AlertTriangle size={13} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                  Above ₹2,000! Explicit re-confirmation required before ordering.
                </div>
              )}
              {!cart.requires_high_value_confirmation && cart.exceeds_default_budget && (
                <div className="warn-banner">
                  Above your default budget of ₹{cart.default_budget}.
                </div>
              )}

              {pendingPreview ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
                  <div className="preview-code" style={{ textAlign: 'center', padding: 6 }}>
                    Ready: {pendingPreview.confirmation_id}
                  </div>
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={busy}
                    onClick={handlePlace}
                  >
                    <CheckCircle2 size={15} />
                    {pendingPreview.requires_high_value_confirmation
                      ? 'Confirm High-Value Order'
                      : 'Confirm & Place Order'}
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy}
                  onClick={handlePreview}
                >
                  Preview Order (Get Confirmation ID)
                </button>
              )}
            </div>
          )}
        </>
      ) : (
        <div className="side-body">
          {!orders?.length ? (
            <div className="muted-box">No orders yet. Place your first safe order!</div>
          ) : (
            orders.map((order) => {
              const isActive = !['DELIVERED', 'CANCELLED'].includes(order.status)
              return (
                <div key={order.order_id} className="order-card">
                  <div className="order-head">
                    <span>{order.order_id}</span>
                    <span className={`status-pill ${order.status}`}>
                      {isActive && <span className="live-dot" />}
                      {order.status}
                    </span>
                  </div>
                  <div className="cart-item-meta">
                    <strong>{order.restaurant_name}</strong> · ₹{Math.round(order.total)} · ~{order.eta_minutes} min
                  </div>
                  <div className="stepper">
                    {LIFECYCLE.map((st, idx) => (
                      <div
                        key={st}
                        className={`step-bar ${
                          order.status === 'DELIVERED'
                            ? 'delivered'
                            : idx <= order.step_index
                            ? 'done'
                            : ''
                        }`}
                        title={st}
                      />
                    ))}
                  </div>
                  <div className="event-log">
                    {order.events?.slice(-3).map((ev, i) => (
                      <div key={`${ev.status}-${i}`}>
                        • <strong>{ev.status}</strong>: {ev.message}
                      </div>
                    ))}
                  </div>
                  <div className="order-actions">
                    {isActive && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => onAdvanceOrder(order.order_id)}
                      >
                        <FastForward size={13} /> Advance Status
                      </button>
                    )}
                    {order.can_cancel && (
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        onClick={() => onCancelOrder(order.order_id)}
                      >
                        <XCircle size={13} /> Cancel
                      </button>
                    )}
                  </div>
                </div>
              )
            })
          )}
        </div>
      )}
    </aside>
  )
}
