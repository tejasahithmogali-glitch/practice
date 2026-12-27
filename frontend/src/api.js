/**
 * REST client for VoltSlot FastAPI backend (Teja's API contracts in docs/api_contracts.md).
 */

const TOKEN_KEY = 'voltslot_access_token'
const USER_KEY = 'voltslot_user'

export function getStoredToken() {
  return localStorage.getItem(TOKEN_KEY)
}

export function getStoredUser() {
  try {
    const raw = localStorage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function saveAuth(authResponse) {
  localStorage.setItem(TOKEN_KEY, authResponse.access_token)
  localStorage.setItem(USER_KEY, JSON.stringify(authResponse.user))
}

export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')

async function request(path, options = {}) {
  const token = getStoredToken()
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  }
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers })
  const text = await res.text()
  const data = text ? JSON.parse(text) : null
  if (!res.ok) {
    const err = new Error(data?.detail || `Request failed (${res.status})`)
    err.status = res.status
    err.data = data
    throw err
  }
  return data
}

export const api = {
  login: (email, password) =>
    request('/api/v1/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  register: (payload) =>
    request('/api/v1/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getStations: (params = {}) => {
    const qs = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== null && v !== undefined && v !== '') qs.set(k, String(v))
    })
    return request(`/api/v1/stations?${qs.toString()}`)
  },
  getStationDetail: (stationId) => request(`/api/v1/stations/${stationId}`),
  getChargerSlots: (chargerId, dateStr) => {
    const qs = dateStr ? `?date=${encodeURIComponent(dateStr)}` : ''
    return request(`/api/v1/chargers/${chargerId}/slots${qs}`)
  },
  holdSlot: (charger_id, start_time, end_time) =>
    request('/api/v1/bookings/hold', {
      method: 'POST',
      body: JSON.stringify({ charger_id, start_time, end_time }),
    }),
  confirmBooking: (bookingId) =>
    request(`/api/v1/bookings/${bookingId}/confirm`, { method: 'POST' }),
  checkinBooking: (bookingId, payload) =>
    request(`/api/v1/bookings/${bookingId}/checkin`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  cancelBooking: (bookingId) =>
    request(`/api/v1/bookings/${bookingId}`, { method: 'DELETE' }),
  getMyBookings: () => request('/api/v1/bookings/my'),
  presignUpload: (filename, content_type = 'image/jpeg') =>
    request('/api/v1/uploads/presign', {
      method: 'POST',
      body: JSON.stringify({ filename, content_type }),
    }),
  reportFault: (chargerId, payload) =>
    request(`/api/v1/chargers/${chargerId}/fault-reports`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  verifyFault: (reportId, vote) =>
    request(`/api/v1/fault-reports/${reportId}/verify`, {
      method: 'POST',
      body: JSON.stringify({ vote }),
    }),
}
