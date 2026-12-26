export type DietType = 'veg' | 'jain' | 'eggetarian' | 'nonveg'

export interface UserProfile {
  id: string
  email: string | null
  name: string
  diet: DietType
  allergens: string[]
  city: string
  address: string
  lat: number
  lng: number
  budget: number
}

export interface CartItem {
  dish_id: string
  name: string
  veg_type: string
  jain_friendly: boolean
  spice_level: number
  allergens: string[]
  unit_price: number
  quantity: number
  line_total: number
  special_instructions?: string | null
}

export interface Cart {
  restaurant_id: string | null
  restaurant_name: string | null
  items: CartItem[]
  subtotal: number
  item_count: number
}

export interface Order {
  id: string
  restaurant_id: string
  restaurant_name: string | null
  status: 'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED'
  total_amount: number
  eta_minutes: number
  delivery_address: string
  items: Array<{
    dish_id: string
    name: string
    price: number
    quantity: number
  }>
  placed_at: string
  cancelled_at?: string | null
}

export interface ToolTrace {
  name: string
  input?: unknown
  output?: string
  status: 'running' | 'done'
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  tools?: ToolTrace[]
}
