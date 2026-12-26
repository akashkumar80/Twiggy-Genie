import type { Cart, Order, ToolTrace, UserProfile } from './types'

const TOKEN_KEY = 'twiggy_token'

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setStoredToken(token: string | null) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token)
  } else {
    localStorage.removeItem(TOKEN_KEY)
  }
}

async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string> | undefined),
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`
  }
  const res = await fetch(path, { ...options, headers })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    let msg = res.statusText || 'Request failed'
    if (typeof err.detail === 'string') {
      msg = err.detail
    } else if (Array.isArray(err.detail) && err.detail.length > 0) {
      msg = err.detail.map((d: { msg?: string }) => d.msg || 'Invalid input').join(', ')
    }
    throw new Error(msg)
  }
  return res.json()
}

export async function registerUser(payload: {
  email: string
  password: string
  name: string
  diet: string
  allergens: string[]
  city: string
  address: string
  budget: number
}): Promise<{ token: string; user: UserProfile }> {
  return apiFetch('/api/auth/register', { method: 'POST', body: JSON.stringify(payload) })
}

export async function loginUser(payload: {
  email: string
  password: string
}): Promise<{ token: string; user: UserProfile }> {
  return apiFetch('/api/auth/login', { method: 'POST', body: JSON.stringify(payload) })
}

export async function fetchMe(): Promise<UserProfile> {
  return apiFetch('/api/auth/me')
}

export async function updateProfile(payload: Partial<UserProfile>): Promise<UserProfile> {
  return apiFetch('/api/auth/profile', { method: 'PATCH', body: JSON.stringify(payload) })
}

export async function fetchCart(): Promise<Cart> {
  return apiFetch('/api/cart')
}

export async function updateCartItemQty(dishId: string, quantity: number): Promise<Cart> {
  return apiFetch(`/api/cart/items/${dishId}`, {
    method: 'PATCH',
    body: JSON.stringify({ quantity }),
  })
}

export async function clearCart(): Promise<Cart> {
  return apiFetch('/api/cart', { method: 'DELETE' })
}

export async function fetchOrders(): Promise<Order[]> {
  return apiFetch('/api/orders')
}

export async function previewOrderApi(): Promise<{
  confirmation_id: string
  total_amount: number
  eta_minutes: number
  requires_high_value_confirm: boolean
  high_value_message?: string
}> {
  return apiFetch('/api/orders/preview', { method: 'POST' })
}

export async function placeOrderApi(
  confirmationId: string,
  highValueConfirmed = false,
): Promise<Order> {
  return apiFetch('/api/orders', {
    method: 'POST',
    body: JSON.stringify({
      confirmation_id: confirmationId,
      high_value_confirmed: highValueConfirmed,
    }),
  })
}

export async function cancelOrderApi(orderId: string): Promise<Order> {
  return apiFetch(`/api/orders/${orderId}/cancel`, { method: 'POST' })
}

export async function streamChat(
  messages: Array<{ role: 'user' | 'assistant'; content: string }>,
  handlers: {
    onToken: (text: string) => void
    onToolCall: (trace: ToolTrace) => void
    onToolResult: (name: string, output: string) => void
    onCart: (cart: Cart) => void
    onDone: () => void
    onError: (err: string) => void
  },
) {
  const token = getStoredToken()
  const res = await fetch('/api/chat', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ messages, stream: true }),
  })

  if (!res.ok || !res.body) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    handlers.onError(err.detail || 'Chat request failed')
    return
  }

  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let receivedDoneOrError = false

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    const chunks = buffer.split(/\r?\n\r?\n/)
    buffer = chunks.pop() || ''

    for (const chunk of chunks) {
      const lines = chunk.split(/\r?\n/)
      let eventType = 'message'
      let dataStr = ''
      for (const line of lines) {
        if (line.startsWith('event:')) eventType = line.slice(6).trim()
        if (line.startsWith('data:')) dataStr += line.slice(5).trim()
      }
      if (!dataStr) continue
      const parsed = JSON.parse(dataStr)
      if (eventType === 'token') handlers.onToken(parsed.text || '')
      else if (eventType === 'tool_call')
        handlers.onToolCall({ name: parsed.name, input: parsed.input, status: 'running' })
      else if (eventType === 'tool_result') handlers.onToolResult(parsed.name, parsed.output)
      else if (eventType === 'cart') handlers.onCart(parsed)
      else if (eventType === 'done') {
        receivedDoneOrError = true
        handlers.onDone()
      } else if (eventType === 'error') {
        receivedDoneOrError = true
        handlers.onError(parsed.detail || 'Agent error')
      }
    }
  }

  if (!receivedDoneOrError) {
    handlers.onDone()
  }
}
