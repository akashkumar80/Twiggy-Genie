import { useEffect, useRef, useState } from 'react'
import {
  Bot,
  ChevronDown,
  ChevronRight,
  LogOut,
  Mic,
  MicOff,
  Send,
  Sparkles,
  User as UserIcon,
  Volume2,
  VolumeX,
  Wrench,
} from 'lucide-react'
import {
  fetchCart,
  fetchMe,
  fetchOrders,
  getStoredToken,
  setStoredToken,
  streamChat,
} from './api'
import { AuthModal } from './components/AuthModal'
import { CartAndOrdersPanel } from './components/CartAndOrdersPanel'
import type { Cart, ChatMessage, Order, ToolTrace, UserProfile } from './types'

const SUGGESTIONS = [
  'Order something spicy under ₹300 that arrives in 30 minutes',
  'Show me top rated restaurants in my city',
  'Kuch light and healthy suggest karo dinner ke liye',
]

export default function App() {
  const [user, setUser] = useState<UserProfile | null>(null)
  const [booting, setBooting] = useState(true)
  const [cart, setCart] = useState<Cart>({
    restaurant_id: null,
    restaurant_name: null,
    items: [],
    subtotal: 0,
    item_count: 0,
  })
  const [orders, setOrders] = useState<Order[]>([])
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      role: 'assistant',
      content:
        'Hi! I am **Genie**, your Twiggy ordering assistant. Tell me what you are craving, your budget, or any spice preference—I will always respect your diet and allergens.',
    },
  ])
  const [input, setInput] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [expandedTools, setExpandedTools] = useState<Record<string, boolean>>({})
  const [voiceEnabled, setVoiceEnabled] = useState(false)
  const [listening, setListening] = useState(false)
  const chatEndRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const token = getStoredToken()
    if (!token) {
      setBooting(false)
      return
    }
    fetchMe()
      .then((u) => {
        setUser(u)
        return Promise.all([fetchCart(), fetchOrders()])
      })
      .then(([c, o]) => {
        setCart(c)
        setOrders(o)
      })
      .catch(() => setStoredToken(null))
      .finally(() => setBooting(false))
  }, [])

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  // Poll active orders every 8s for live status transitions
  useEffect(() => {
    if (!user) return
    const hasActive = orders.some(
      (o) => o.status !== 'DELIVERED' && o.status !== 'CANCELLED',
    )
    if (!hasActive) return
    const id = setInterval(() => {
      fetchOrders().then(setOrders).catch(() => {})
    }, 8000)
    return () => clearInterval(id)
  }, [user, orders])

  const speak = (text: string) => {
    if (!voiceEnabled || typeof window === 'undefined' || !('speechSynthesis' in window)) return
    window.speechSynthesis.cancel()
    const utter = new SpeechSynthesisUtterance(text.replace(/[*_`#]/g, ''))
    window.speechSynthesis.speak(utter)
  }

  const startVoiceInput = () => {
    const SpeechRec =
      (window as unknown as { SpeechRecognition?: new () => any; webkitSpeechRecognition?: new () => any })
        .SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => any }).webkitSpeechRecognition
    if (!SpeechRec) return
    const rec = new SpeechRec()
    rec.lang = 'en-IN'
    rec.interimResults = false
    setListening(true)
    rec.onresult = (e: any) => {
      const transcript = e.results[0][0].transcript
      setInput((prev) => (prev ? `${prev} ${transcript}` : transcript))
    }
    rec.onend = () => setListening(false)
    rec.onerror = () => setListening(false)
    rec.start()
  }

  const sendMessage = async (textOverride?: string) => {
    const text = (textOverride ?? input).trim()
    if (!text || streaming) return

    const userMsg: ChatMessage = { id: crypto.randomUUID(), role: 'user', content: text }
    const assistantId = crypto.randomUUID()
    const nextHistory = [...messages.filter((m) => m.id !== 'welcome'), userMsg]

    setMessages((prev) => [
      ...prev,
      userMsg,
      { id: assistantId, role: 'assistant', content: '', tools: [] },
    ])
    setInput('')
    setStreaming(true)

    let fullReply = ''
    try {
      await streamChat(
        nextHistory.map((m) => ({ role: m.role, content: m.content })),
        {
          onToken: (tok) => {
            fullReply += tok
            setMessages((prev) =>
              prev.map((m) => (m.id === assistantId ? { ...m, content: m.content + tok } : m)),
            )
          },
          onToolCall: (trace: ToolTrace) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, tools: [...(m.tools || []), trace] } : m,
              ),
            )
          },
          onToolResult: (name, output) => {
            setMessages((prev) =>
              prev.map((m) => {
                if (m.id !== assistantId) return m
                const tools = [...(m.tools || [])]
                const idx = tools.findLastIndex((t) => t.name === name && t.status === 'running')
                if (idx >= 0) tools[idx] = { ...tools[idx], output, status: 'done' }
                return { ...m, tools }
              }),
            )
            if (name === 'place_order' || name === 'cancel_order') {
              fetchOrders().then(setOrders).catch(() => {})
            }
          },
          onCart: (updatedCart) => setCart(updatedCart),
          onDone: () => {
            setStreaming(false)
            if (!fullReply) {
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId && !m.content
                    ? { ...m, content: 'No response text was returned by the model.' }
                    : m,
                ),
              )
            } else {
              speak(fullReply)
            }
          },
          onError: (err) => {
            setStreaming(false)
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, content: `Error: ${err}` } : m,
              ),
            )
          },
        },
      )
    } catch (err) {
      setStreaming(false)
      const msg = err instanceof Error ? err.message : 'Network error'
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantId ? { ...m, content: `Error: ${msg}` } : m)),
      )
    }
  }

  if (booting) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-950 text-slate-400 text-sm">
        Loading Twiggy & Genie...
      </div>
    )
  }

  if (!user) {
    return (
      <AuthModal
        onSuccess={(u) => {
          setUser(u)
          fetchCart().then(setCart).catch(() => {})
          fetchOrders().then(setOrders).catch(() => {})
        }}
      />
    )
  }

  return (
    <div className="min-h-screen flex flex-col bg-slate-950 text-slate-100">
      {/* Header */}
      <header className="border-b border-slate-800 bg-slate-900/80 px-4 py-3">
        <div className="mx-auto max-w-7xl flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-orange-500 text-white font-bold">
              T
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-white">Twiggy Genie</span>
                <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                  MCP Powered
                </span>
              </div>
              <div className="text-xs text-slate-400">
                {user.city} · Diet: <span className="text-slate-200 uppercase">{user.diet}</span>
                {user.allergens.length > 0 && (
                  <>
                    {' '}
                    · No{' '}
                    <span className="text-red-300">{user.allergens.join(', ')}</span>
                  </>
                )}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => setVoiceEnabled((v) => !v)}
              title="Toggle voice reply"
              className={`rounded-lg border p-2 text-xs transition ${
                voiceEnabled
                  ? 'border-orange-500 bg-orange-500/15 text-orange-300'
                  : 'border-slate-700 text-slate-400 hover:text-white'
              }`}
            >
              {voiceEnabled ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
            </button>
            <button
              onClick={() => {
                setStoredToken(null)
                setUser(null)
              }}
              className="flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:border-slate-500"
            >
              <LogOut className="w-3.5 h-3.5" /> Logout
            </button>
          </div>
        </div>
      </header>

      {/* Main Layout */}
      <main className="mx-auto w-full max-w-7xl flex-1 grid grid-cols-1 lg:grid-cols-12 gap-4 p-4 overflow-hidden">
        {/* Chat Column */}
        <section className="lg:col-span-8 flex flex-col rounded-2xl border border-slate-800 bg-slate-900/50 overflow-hidden h-[calc(100vh-7rem)]">
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {messages.map((m) => (
              <div
                key={m.id}
                className={`flex gap-3 ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                {m.role === 'assistant' && (
                  <div className="h-8 w-8 shrink-0 rounded-xl bg-orange-500/20 flex items-center justify-center text-orange-400">
                    <Bot className="w-4 h-4" />
                  </div>
                )}

                <div
                  className={`max-w-[82%] space-y-2 ${
                    m.role === 'user'
                      ? 'rounded-2xl rounded-tr-sm bg-orange-500 px-4 py-2.5 text-sm text-white'
                      : 'rounded-2xl rounded-tl-sm border border-slate-800 bg-slate-900 px-4 py-3 text-sm text-slate-200'
                  }`}
                >
                  {m.tools && m.tools.length > 0 && (
                    <div className="space-y-1.5 mb-2">
                      {m.tools.map((t, idx) => {
                        const key = `${m.id}-${idx}`
                        const open = !!expandedTools[key]
                        return (
                          <div
                            key={key}
                            className="rounded-lg border border-slate-700/70 bg-slate-950/70 text-xs"
                          >
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedTools((prev) => ({ ...prev, [key]: !prev[key] }))
                              }
                              className="w-full flex items-center justify-between px-2.5 py-1.5 text-left"
                            >
                              <span className="flex items-center gap-1.5 text-slate-300 font-mono">
                                <Wrench className="w-3 h-3 text-orange-400" />
                                {t.name}
                                <span
                                  className={`text-[10px] ${
                                    t.status === 'running' ? 'text-amber-400' : 'text-emerald-400'
                                  }`}
                                >
                                  ({t.status})
                                </span>
                              </span>
                              {open ? (
                                <ChevronDown className="w-3.5 h-3.5 text-slate-500" />
                              ) : (
                                <ChevronRight className="w-3.5 h-3.5 text-slate-500" />
                              )}
                            </button>
                            {open && (
                              <div className="border-t border-slate-800 px-2.5 py-2 font-mono text-[11px] text-slate-400 space-y-1 overflow-x-auto">
                                <div>args: {JSON.stringify(t.input)}</div>
                                {t.output && <div className="truncate">out: {t.output}</div>}
                              </div>
                            )}
                          </div>
                        )
                      })}
                    </div>
                  )}

                  <div className="whitespace-pre-wrap leading-relaxed">
                    {m.content || (streaming ? 'Thinking...' : '')}
                  </div>
                </div>

                {m.role === 'user' && (
                  <div className="h-8 w-8 shrink-0 rounded-xl bg-slate-800 flex items-center justify-center text-slate-300">
                    <UserIcon className="w-4 h-4" />
                  </div>
                )}
              </div>
            ))}
            <div ref={chatEndRef} />
          </div>

          {/* Quick Suggestions */}
          {messages.length <= 2 && (
            <div className="px-4 pb-2 flex flex-wrap gap-2">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  onClick={() => sendMessage(s)}
                  className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-800/70 px-3 py-1 text-xs text-slate-300 hover:border-orange-500 hover:text-white transition"
                >
                  <Sparkles className="w-3 h-3 text-orange-400" /> {s}
                </button>
              ))}
            </div>
          )}

          {/* Input Bar */}
          <form
            onSubmit={(e) => {
              e.preventDefault()
              sendMessage()
            }}
            className="border-t border-slate-800 p-3 flex items-center gap-2 bg-slate-900/90"
          >
            <button
              type="button"
              onClick={startVoiceInput}
              title="Voice input"
              className={`rounded-xl p-2.5 transition ${
                listening
                  ? 'bg-red-500 text-white animate-pulse'
                  : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
              }`}
            >
              {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
            </button>
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask Genie to order food, edit cart, or track an order..."
              className="flex-1 rounded-xl border border-slate-700 bg-slate-800 px-3.5 py-2.5 text-sm text-white placeholder-slate-400 focus:border-orange-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={streaming || !input.trim()}
              className="rounded-xl bg-orange-500 px-4 py-2.5 text-sm font-semibold text-white hover:bg-orange-600 disabled:opacity-50 transition flex items-center gap-1.5"
            >
              <Send className="w-4 h-4" /> Send
            </button>
          </form>
        </section>

        {/* Cart & Orders Panel */}
        <div className="lg:col-span-4 h-[calc(100vh-7rem)]">
          <CartAndOrdersPanel
            cart={cart}
            orders={orders}
            onCartChange={setCart}
            onOrderPlaced={(o) =>
              setOrders((prev) => [o, ...prev.filter((x) => x.id !== o.id)])
            }
          />
        </div>
      </main>
    </div>
  )
}
