import { useCallback, useEffect, useMemo, useState } from 'react'
import { Clock, ShieldCheck } from 'lucide-react'
import { api, clearAuth, getStoredUser } from './api'
import { useLiveUpdates } from './hooks/useLiveUpdates'
import { TopBar } from './components/TopBar'
import { LiveMap } from './components/LiveMap'
import { StationSheet } from './components/StationSheet'
import { BookingModal } from './components/BookingModal'
import { FaultModal } from './components/FaultModal'
import { MyBookingsDrawer } from './components/MyBookingsDrawer'
import { AuthModal } from './components/AuthModal'

const DEFAULT_LOCATION = { lat: 12.9716, lng: 77.5946 }

function pinBadgeClass(pinColor) {
  if (pinColor === 'GREEN') return 'badge-green'
  if (pinColor === 'AMBER') return 'badge-amber'
  if (pinColor === 'RED') return 'badge-red'
  return 'badge-grey'
}

export default function App() {
  const [stations, setStations] = useState([])
  const [loadingStations, setLoadingStations] = useState(true)
  const [apiError, setApiError] = useState('')

  const [search, setSearch] = useState('')
  const [connector, setConnector] = useState('')
  const [minKw, setMinKw] = useState('')
  const [availableOnly, setAvailableOnly] = useState(false)

  const [selectedId, setSelectedId] = useState(null)
  const [stationDetail, setStationDetail] = useState(null)
  const [loadingDetail, setLoadingDetail] = useState(false)

  const [user, setUser] = useState(() => getStoredUser())
  const [showAuth, setShowAuth] = useState(false)
  const [pendingAction, setPendingAction] = useState(null)

  const [activeBooking, setActiveBooking] = useState(null)
  const [faultTarget, setFaultTarget] = useState(null)
  const [showBookings, setShowBookings] = useState(false)
  const [myBookings, setMyBookings] = useState([])
  const [toasts, setToasts] = useState([])

  const pushToast = useCallback((text) => {
    const id = Math.random().toString(36).slice(2)
    setToasts((prev) => [...prev.slice(-2), { id, text }])
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id))
    }, 3600)
  }, [])

  const fetchStations = useCallback(async () => {
    try {
      setApiError('')
      const data = await api.getStations({
        lat: DEFAULT_LOCATION.lat,
        lng: DEFAULT_LOCATION.lng,
        connector,
        min_kw: minKw,
        available_only: availableOnly ? 'true' : '',
      })
      setStations(data)
    } catch (err) {
      setApiError(
        `Backend unreachable (${err.message}). Start FastAPI on http://localhost:8000.`
      )
    } finally {
      setLoadingStations(false)
    }
  }, [connector, minKw, availableOnly])

  const fetchDetail = useCallback(async (id) => {
    if (!id) {
      setStationDetail(null)
      return
    }
    setLoadingDetail(true)
    try {
      const detail = await api.getStationDetail(id)
      setStationDetail(detail)
    } catch (err) {
      pushToast(`Could not load station: ${err.message}`)
    } finally {
      setLoadingDetail(false)
    }
  }, [pushToast])

  useEffect(() => {
    fetchStations()
  }, [fetchStations])

  useEffect(() => {
    if (selectedId) fetchDetail(selectedId)
  }, [selectedId, fetchDetail])

  const tiles = useMemo(() => stations.map((s) => s.geohash_5), [stations])

  const { connected: wsConnected } = useLiveUpdates({
    tiles,
    stations: selectedId ? [selectedId] : [],
    onEvent: (msg) => {
      if (msg.event === 'charger.faulted') {
        pushToast(`Live update: charger flagged ${msg.data?.new_status || 'FAULTY'}`)
      } else if (msg.event === 'status.updated') {
        pushToast(`Live update: stall status → ${msg.data?.new_status}`)
      } else if (msg.event === 'slot.confirmed') {
        pushToast('Live update: a slot was just booked')
      }
      fetchStations()
      if (selectedId && msg.station_id === selectedId) {
        fetchDetail(selectedId)
      }
    },
  })

  const filteredStations = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return stations
    return stations.filter(
      (s) =>
        s.name.toLowerCase().includes(q) ||
        s.address.toLowerCase().includes(q) ||
        s.operator_name.toLowerCase().includes(q)
    )
  }, [stations, search])

  const requireAuth = (fn) => {
    if (!user) {
      setPendingAction(() => fn)
      setShowAuth(true)
      return false
    }
    fn()
    return true
  }

  const handlePickSlot = (charger, station, slot) => {
    requireAuth(async () => {
      try {
        const held = await api.holdSlot(charger.id, slot.start_time, slot.end_time)
        setActiveBooking({ booking: held, station })
        pushToast(`Slot held for 5 min on Stall ${charger.label}`)
        fetchDetail(station.id)
      } catch (err) {
        pushToast(err.message)
      }
    })
  }

  const handleReportFault = (charger, station) => {
    requireAuth(() => {
      setFaultTarget({ charger, station })
    })
  }

  const handleVoteFault = (reportId, vote) => {
    requireAuth(async () => {
      try {
        const res = await api.verifyFault(reportId, vote)
        pushToast(res.message)
        fetchStations()
        if (selectedId) fetchDetail(selectedId)
      } catch (err) {
        pushToast(err.message)
      }
    })
  }

  const handleOpenBookings = async () => {
    if (!user) {
      setShowAuth(true)
      return
    }
    try {
      const list = await api.getMyBookings()
      setMyBookings(list)
      setShowBookings(true)
    } catch (err) {
      pushToast(err.message)
    }
  }

  const handleLogout = () => {
    clearAuth()
    setUser(null)
    setMyBookings([])
    pushToast('Signed out')
  }

  const handleAuthenticated = (authedUser) => {
    setUser(authedUser)
    pushToast(`Welcome, ${authedUser.name}`)
    if (pendingAction) {
      const fn = pendingAction
      setPendingAction(null)
      setTimeout(fn, 50)
    }
  }

  return (
    <div className="app-shell">
      <TopBar
        search={search}
        onSearchChange={setSearch}
        connector={connector}
        onConnectorChange={setConnector}
        minKw={minKw}
        onMinKwChange={setMinKw}
        availableOnly={availableOnly}
        onAvailableOnlyChange={setAvailableOnly}
        wsConnected={wsConnected}
        user={user}
        onOpenAuth={() => setShowAuth(true)}
        onLogout={handleLogout}
        onOpenBookings={handleOpenBookings}
      />

      {toasts.length > 0 && (
        <div className="toast-stack">
          {toasts.map((t) => (
            <div key={t.id} className="toast">
              {t.text}
            </div>
          ))}
        </div>
      )}

      <div className="workspace">
        <aside className="sidebar">
          <div className="sidebar-header">
            <span>{filteredStations.length} stations nearby</span>
            <span>Sorted by distance</span>
          </div>
          <div className="station-list">
            {apiError && <div className="alert alert-error">{apiError}</div>}
            {loadingStations && (
              <div style={{ padding: 14, fontSize: 13, color: 'var(--text-subtle)' }}>
                Loading live charger status…
              </div>
            )}
            {!loadingStations && filteredStations.length === 0 && !apiError && (
              <div style={{ padding: 14, fontSize: 13, color: 'var(--text-subtle)' }}>
                No stations match your filters.
              </div>
            )}
            {filteredStations.map((st) => (
              <button
                key={st.id}
                type="button"
                className={`station-card ${st.id === selectedId ? 'selected' : ''}`}
                onClick={() => setSelectedId(st.id)}
              >
                <div className="station-card-top">
                  <div className="station-card-name">{st.name}</div>
                  <span className={`badge ${pinBadgeClass(st.pin_color)}`}>
                    {st.available_count}/{st.total_count} free
                  </span>
                </div>
                <div className="station-card-meta">
                  {st.operator_name} · {st.distance_km ?? '—'} km · up to {st.max_kw} kW
                </div>
                <div className="station-card-stats">
                  <span className="badge badge-grey">
                    <Clock size={10} />
                    {st.min_wait_minutes === 0
                      ? '0m wait'
                      : st.min_wait_minutes > 0
                        ? `~${st.min_wait_minutes}m wait`
                        : 'Down'}
                  </span>
                  <span className="badge badge-grey">
                    <ShieldCheck size={10} />
                    {Math.round(st.reliability_score)}% reliable
                  </span>
                  {st.connector_types.map((c) => (
                    <span key={c} className="amenity-pill">
                      {c}
                    </span>
                  ))}
                </div>
              </button>
            ))}
          </div>
        </aside>

        <main className="map-stage">
          <LiveMap
            stations={filteredStations}
            selectedId={selectedId}
            onSelectStation={setSelectedId}
          />
          <StationSheet
            station={stationDetail}
            loading={loadingDetail}
            onClose={() => {
              setSelectedId(null)
              setStationDetail(null)
            }}
            onPickSlot={handlePickSlot}
            onReportFault={handleReportFault}
            onVoteFault={handleVoteFault}
          />
        </main>
      </div>

      {activeBooking && (
        <BookingModal
          booking={activeBooking.booking}
          station={activeBooking.station}
          onClose={() => setActiveBooking(null)}
          onUpdated={() => {
            fetchStations()
            if (selectedId) fetchDetail(selectedId)
          }}
        />
      )}

      {faultTarget && (
        <FaultModal
          charger={faultTarget.charger}
          station={faultTarget.station}
          onClose={() => setFaultTarget(null)}
          onSubmitted={() => {
            fetchStations()
            if (selectedId) fetchDetail(selectedId)
          }}
        />
      )}

      {showBookings && (
        <MyBookingsDrawer
          bookings={myBookings}
          onClose={() => setShowBookings(false)}
          onSelectBooking={(b) => {
            setShowBookings(false)
            const st = stations.find((s) => s.id === b.station_id)
            setActiveBooking({ booking: b, station: st })
          }}
        />
      )}

      {showAuth && (
        <AuthModal onClose={() => setShowAuth(false)} onAuthenticated={handleAuthenticated} />
      )}
    </div>
  )
}
