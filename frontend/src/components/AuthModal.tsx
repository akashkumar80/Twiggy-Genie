import { useState } from 'react'
import { loginUser, registerUser, setStoredToken } from '../api'
import type { DietType, UserProfile } from '../types'

const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
const ALLERGEN_OPTIONS = ['peanut', 'tree_nut', 'dairy', 'gluten', 'soy', 'egg', 'shellfish']

export function AuthModal({ onSuccess }: { onSuccess: (user: UserProfile) => void }) {
  const [mode, setMode] = useState<'login' | 'register'>('register')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('Aakash')
  const [diet, setDiet] = useState<DietType>('veg')
  const [allergens, setAllergens] = useState<string[]>(['peanut'])
  const [city, setCity] = useState('Bengaluru')
  const [address, setAddress] = useState('Indiranagar, 100 Feet Road')
  const [budget, setBudget] = useState(500)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const toggleAllergen = (item: string) => {
    setAllergens((prev) => (prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item]))
  }

  const validateForm = (): string | null => {
    const cleanEmail = email.trim()
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      return 'Please enter a valid email address.'
    }
    if (mode === 'login') {
      if (!password) return 'Password is required.'
      return null
    }
    if (name.trim().length < 2) return 'Name must be at least 2 characters.'
    if (password.length < 6 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) {
      return 'Password must be at least 6 characters and include a letter and a number.'
    }
    if (address.trim().length < 3) return 'Please enter a valid delivery address (at least 3 characters).'
    if (!Number.isFinite(budget) || budget < 50 || budget > 50000) {
      return 'Budget must be between ₹50 and ₹50,000.'
    }
    return null
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    const validationError = validateForm()
    if (validationError) {
      setError(validationError)
      return
    }
    setLoading(true)
    try {
      const res =
        mode === 'login'
          ? await loginUser({ email, password })
          : await registerUser({ email, password, name, diet, allergens, city, address, budget })
      setStoredToken(res.token)
      onSuccess(res.user)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-950 p-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900/90 p-6 shadow-2xl">
        <div className="mb-6 text-center">
          <div className="inline-flex items-center gap-2 rounded-full bg-orange-500/15 px-3 py-1 text-xs font-semibold text-orange-400">
            Twiggy × Genie
          </div>
          <h1 className="mt-2 text-2xl font-bold text-white">
            {mode === 'login' ? 'Welcome back' : 'Create your Twiggy profile'}
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Your diet, allergens, and city are enforced on every order.
          </p>
        </div>

        <div className="mb-5 grid grid-cols-2 rounded-xl bg-slate-800 p-1 text-sm">
          <button
            type="button"
            onClick={() => setMode('register')}
            className={`rounded-lg py-2 font-medium transition ${
              mode === 'register' ? 'bg-orange-500 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            Sign Up
          </button>
          <button
            type="button"
            onClick={() => setMode('login')}
            className={`rounded-lg py-2 font-medium transition ${
              mode === 'login' ? 'bg-orange-500 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            Log In
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {mode === 'register' && (
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1">Name</label>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                className="w-full rounded-xl border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-white focus:border-orange-500 focus:outline-none"
              />
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1">Email</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              placeholder="you@example.com"
              className="w-full rounded-xl border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-white focus:border-orange-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-300 mb-1">Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              minLength={6}
              placeholder="Min 6 characters"
              className="w-full rounded-xl border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-white focus:border-orange-500 focus:outline-none"
            />
          </div>

          {mode === 'register' && (
            <>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">City</label>
                  <select
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    className="w-full rounded-xl border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-white focus:border-orange-500 focus:outline-none"
                  >
                    {CITIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Diet</label>
                  <select
                    value={diet}
                    onChange={(e) => setDiet(e.target.value as DietType)}
                    className="w-full rounded-xl border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-white focus:border-orange-500 focus:outline-none"
                  >
                    <option value="veg">Veg</option>
                    <option value="jain">Jain</option>
                    <option value="eggetarian">Eggetarian</option>
                    <option value="nonveg">Non-Veg</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div className="col-span-2">
                  <label className="block text-xs font-medium text-slate-300 mb-1">Address</label>
                  <input
                    value={address}
                    onChange={(e) => setAddress(e.target.value)}
                    className="w-full rounded-xl border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-white focus:border-orange-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1">Budget (₹)</label>
                  <input
                    type="number"
                    value={budget}
                    onChange={(e) => setBudget(Number(e.target.value))}
                    min={50}
                    className="w-full rounded-xl border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-white focus:border-orange-500 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5">Allergens</label>
                <div className="flex flex-wrap gap-1.5">
                  {ALLERGEN_OPTIONS.map((a) => (
                    <button
                      key={a}
                      type="button"
                      onClick={() => toggleAllergen(a)}
                      className={`rounded-lg px-2.5 py-1 text-xs font-medium border transition ${
                        allergens.includes(a)
                          ? 'border-red-500 bg-red-500/20 text-red-300'
                          : 'border-slate-700 bg-slate-800 text-slate-400 hover:text-white'
                      }`}
                    >
                      {a}
                    </button>
                  ))}
                </div>
              </div>
            </>
          )}

          {error && (
            <div className="rounded-xl border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full rounded-xl bg-orange-500 py-2.5 text-sm font-semibold text-white hover:bg-orange-600 disabled:opacity-50 transition"
          >
            {loading ? 'Please wait...' : mode === 'login' ? 'Log In' : 'Create Account & Start Ordering'}
          </button>
        </form>
      </div>
    </div>
  )
}
