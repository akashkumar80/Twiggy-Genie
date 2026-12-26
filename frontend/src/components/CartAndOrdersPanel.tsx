import { useState } from 'react'
import { Minus, Plus, ShoppingBag, Trash2, CheckCircle2, Clock, XCircle } from 'lucide-react'
import { cancelOrderApi, clearCart, placeOrderApi, previewOrderApi, updateCartItemQty } from '../api'
import type { Cart, Order } from '../types'

const ORDER_STAGES: Order['status'][] = [
  'PLACED',
  'ACCEPTED',
  'PREPARING',
  'OUT_FOR_DELIVERY',
  'DELIVERED',
]

export function CartAndOrdersPanel({
  cart,
  orders,
  onCartChange,
  onOrderPlaced,
}: {
  cart: Cart
  orders: Order[]
  onCartChange: (c: Cart) => void
  onOrderPlaced: (o: Order) => void
}) {
  const [previewInfo, setPreviewInfo] = useState<{
    confirmation_id: string
    total_amount: number
    eta_minutes: number
    requires_high_value_confirm: boolean
    high_value_message?: string
  } | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const handleQty = async (dishId: string, qty: number) => {
    setBusy(true)
    setErr(null)
    setPreviewInfo(null)
    try {
      const updated = await updateCartItemQty(dishId, qty)
      onCartChange(updated)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Failed to update cart')
    } finally {
      setBusy(false)
    }
  }

  const handleClear = async () => {
    setBusy(true)
    setPreviewInfo(null)
    try {
      onCartChange(await clearCart())
    } finally {
      setBusy(false)
    }
  }

  const handlePreview = async () => {
    setBusy(true)
    setErr(null)
    try {
      const p = await previewOrderApi()
      setPreviewInfo(p)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Preview failed')
    } finally {
      setBusy(false)
    }
  }

  const handlePlace = async () => {
    if (!previewInfo) return
    setBusy(true)
    setErr(null)
    try {
      const order = await placeOrderApi(
        previewInfo.confirmation_id,
        previewInfo.requires_high_value_confirm,
      )
      setPreviewInfo(null)
      onCartChange({ restaurant_id: null, restaurant_name: null, items: [], subtotal: 0, item_count: 0 })
      onOrderPlaced(order)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Place order failed')
    } finally {
      setBusy(false)
    }
  }

  const handleCancel = async (orderId: string) => {
    setBusy(true)
    setErr(null)
    try {
      const updated = await cancelOrderApi(orderId)
      onOrderPlaced(updated)
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Cancel failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <aside className="flex flex-col gap-4 h-full overflow-y-auto">
      {/* Live Cart */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <ShoppingBag className="w-4 h-4 text-orange-400" />
            <h2 className="font-semibold text-sm text-white">Live Cart</h2>
            {cart.item_count > 0 && (
              <span className="rounded-full bg-orange-500/20 px-2 py-0.5 text-xs text-orange-300">
                {cart.item_count}
              </span>
            )}
          </div>
          {cart.items.length > 0 && (
            <button
              onClick={handleClear}
              disabled={busy}
              className="text-xs text-slate-400 hover:text-red-400 flex items-center gap-1"
            >
              <Trash2 className="w-3.5 h-3.5" /> Clear
            </button>
          )}
        </div>

        {cart.restaurant_name && (
          <div className="mb-3 rounded-lg bg-slate-800/80 px-3 py-1.5 text-xs text-slate-300">
            From <span className="font-semibold text-white">{cart.restaurant_name}</span>
          </div>
        )}

        {cart.items.length === 0 ? (
          <p className="text-xs text-slate-500 py-4 text-center">
            Your cart is empty. Ask Genie to find something delicious!
          </p>
        ) : (
          <div className="space-y-2.5">
            {cart.items.map((item) => (
              <div
                key={item.dish_id}
                className="flex items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/60 p-2.5"
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium text-white truncate">{item.name}</div>
                  <div className="text-[11px] text-slate-400">
                    ₹{item.unit_price} · {item.veg_type}
                    {item.jain_friendly ? ' · Jain' : ''}
                  </div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <button
                    onClick={() => handleQty(item.dish_id, item.quantity - 1)}
                    disabled={busy}
                    className="rounded-md bg-slate-800 p-1 text-slate-300 hover:bg-slate-700"
                  >
                    <Minus className="w-3 h-3" />
                  </button>
                  <span className="w-5 text-center text-xs font-semibold">{item.quantity}</span>
                  <button
                    onClick={() => handleQty(item.dish_id, item.quantity + 1)}
                    disabled={busy}
                    className="rounded-md bg-slate-800 p-1 text-slate-300 hover:bg-slate-700"
                  >
                    <Plus className="w-3 h-3" />
                  </button>
                </div>
              </div>
            ))}

            <div className="border-t border-slate-800 pt-3 flex items-center justify-between text-sm font-semibold">
              <span className="text-slate-300">Subtotal</span>
              <span className="text-white">₹{cart.subtotal}</span>
            </div>

            {!previewInfo ? (
              <button
                onClick={handlePreview}
                disabled={busy}
                className="w-full rounded-xl bg-slate-800 hover:bg-slate-700 py-2 text-xs font-semibold text-white transition"
              >
                Preview Order
              </button>
            ) : (
              <div className="rounded-xl border border-orange-500/40 bg-orange-500/10 p-3 space-y-2">
                <div className="text-xs text-orange-200 flex items-center justify-between">
                  <span>ETA: ~{previewInfo.eta_minutes} mins</span>
                  <span className="font-bold">Total: ₹{previewInfo.total_amount}</span>
                </div>
                {previewInfo.requires_high_value_confirm && (
                  <div className="text-[11px] text-amber-300">
                    High-value order (&gt; ₹2,000). Click below to confirm.
                  </div>
                )}
                <button
                  onClick={handlePlace}
                  disabled={busy}
                  className="w-full rounded-lg bg-orange-500 hover:bg-orange-600 py-2 text-xs font-semibold text-white transition"
                >
                  {previewInfo.requires_high_value_confirm
                    ? 'Confirm High-Value Order'
                    : 'Confirm & Place Order'}
                </button>
              </div>
            )}
          </div>
        )}

        {err && <div className="mt-2 text-xs text-red-400">{err}</div>}
      </div>

      {/* Live Orders */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="flex items-center gap-2 mb-3">
          <Clock className="w-4 h-4 text-emerald-400" />
          <h2 className="font-semibold text-sm text-white">Live Orders</h2>
        </div>

        {orders.length === 0 ? (
          <p className="text-xs text-slate-500 text-center py-3">No orders placed yet.</p>
        ) : (
          <div className="space-y-3">
            {orders.slice(0, 4).map((o) => {
              const stageIdx = ORDER_STAGES.indexOf(o.status)
              const canCancel = o.status === 'PLACED' || o.status === 'ACCEPTED' || o.status === 'PREPARING'
              return (
                <div
                  key={o.id}
                  className="rounded-xl border border-slate-800 bg-slate-950/60 p-3 space-y-2"
                >
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-white">{o.id}</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        o.status === 'CANCELLED'
                          ? 'bg-red-500/20 text-red-300'
                          : o.status === 'DELIVERED'
                            ? 'bg-emerald-500/20 text-emerald-300'
                            : 'bg-sky-500/20 text-sky-300'
                      }`}
                    >
                      {o.status}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {o.restaurant_name || o.restaurant_id} · ₹{o.total_amount} · ETA {o.eta_minutes}m
                  </div>

                  {o.status !== 'CANCELLED' && (
                    <div className="grid grid-cols-5 gap-1 pt-1">
                      {ORDER_STAGES.map((s, idx) => (
                        <div
                          key={s}
                          title={s}
                          className={`h-1.5 rounded-full ${
                            idx <= stageIdx ? 'bg-emerald-400' : 'bg-slate-800'
                          }`}
                        />
                      ))}
                    </div>
                  )}

                  {o.status === 'DELIVERED' && (
                    <div className="flex items-center gap-1 text-[11px] text-emerald-400">
                      <CheckCircle2 className="w-3.5 h-3.5" /> Delivered!
                    </div>
                  )}

                  {canCancel && (
                    <button
                      onClick={() => handleCancel(o.id)}
                      disabled={busy}
                      className="flex items-center gap-1 text-[11px] text-slate-400 hover:text-red-400"
                    >
                      <XCircle className="w-3 h-3" /> Cancel Order
                    </button>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>
    </aside>
  )
}
