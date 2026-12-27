import { useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Navigation,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
  X,
} from 'lucide-react'
import { api } from '../api'

function statusBadgeClass(status) {
  if (status === 'AVAILABLE') return 'badge-green'
  if (status === 'CHARGING' || status === 'SUSPECTED_FAULT') return 'badge-amber'
  if (status === 'FAULTY' || status === 'OFFLINE') return 'badge-red'
  return 'badge-grey'
}

function formatSlotTime(iso) {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

export function StationSheet({
  station,
  loading,
  onClose,
  onPickSlot,
  onReportFault,
  onVoteFault,
}) {
  const [expandedChargerId, setExpandedChargerId] = useState(null)
  const [slotsByCharger, setSlotsByCharger] = useState({})
  const [loadingSlots, setLoadingSlots] = useState(false)

  useEffect(() => {
    setExpandedChargerId(null)
    setSlotsByCharger({})
  }, [station?.id])

  // Refresh the currently expanded charger's slots whenever live station state updates
  useEffect(() => {
    if (!expandedChargerId || !station) return
    let active = true
    api
      .getChargerSlots(expandedChargerId)
      .then((res) => {
        if (!active) return
        const upcoming = res.slots.filter((s) => s.reason !== 'PAST').slice(0, 9)
        setSlotsByCharger((prev) => ({ ...prev, [expandedChargerId]: upcoming }))
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [station, expandedChargerId])

  if (!station && !loading) return null

  const toggleSlots = async (chargerId) => {
    if (expandedChargerId === chargerId) {
      setExpandedChargerId(null)
      return
    }
    setExpandedChargerId(chargerId)
    if (!slotsByCharger[chargerId]) {
      setLoadingSlots(true)
      try {
        const res = await api.getChargerSlots(chargerId)
        const upcoming = res.slots.filter((s) => s.reason !== 'PAST').slice(0, 9)
        setSlotsByCharger((prev) => ({ ...prev, [chargerId]: upcoming }))
      } finally {
        setLoadingSlots(false)
      }
    }
  }

  const mapsUrl = station
    ? `https://www.google.com/maps/dir/?api=1&destination=${station.latitude},${station.longitude}`
    : '#'

  const topWait = station?.wait_time?.min_wait_minutes
  const primaryConf = station?.wait_time?.by_connector?.[0]

  return (
    <aside className="detail-drawer">
      <div className="drawer-header">
        <div>
          <h2>{loading && !station ? 'Loading station…' : station.name}</h2>
          {station && (
            <div className="drawer-sub">
              {station.operator_name} · {station.address}
            </div>
          )}
        </div>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Close details">
          <X size={16} />
        </button>
      </div>

      {station && (
        <div className="drawer-body">
          <div className="metric-row">
            <div className="metric-card">
              <div className="metric-label">
                <Clock size={11} style={{ verticalAlign: '-1px', marginRight: 4 }} />
                Estimated Wait
              </div>
              <div className="metric-value">
                {topWait === 0
                  ? '0 min'
                  : topWait !== null && topWait >= 0
                    ? `~${topWait} min`
                    : 'N/A'}
              </div>
              <div className="metric-note">
                Confidence: <strong>{primaryConf?.confidence || 'LOW'}</strong>
              </div>
            </div>

            <div className="metric-card">
              <div className="metric-label">
                <ShieldCheck size={11} style={{ verticalAlign: '-1px', marginRight: 4 }} />
                Reliability
              </div>
              <div className="metric-value">{Math.round(station.reliability_score)}%</div>
              <div className="metric-note">Live health + reports</div>
            </div>
          </div>

          {station.amenities?.length > 0 && (
            <div className="amenity-row">
              {station.amenities.map((a) => (
                <span key={a} className="amenity-pill">
                  {a.replace('_', ' ')}
                </span>
              ))}
              <a
                href={mapsUrl}
                target="_blank"
                rel="noreferrer"
                className="btn btn-ghost btn-sm"
                style={{ marginLeft: 'auto', textDecoration: 'none' }}
              >
                <Navigation size={12} />
                Directions
              </a>
            </div>
          )}

          <div>
            <h3 className="section-title">Wait Time by Connector</h3>
            {station.wait_time.by_connector.map((b) => (
              <div
                key={b.connector_type}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  padding: '8px 10px',
                  borderRadius: 9,
                  background: 'var(--surface-muted)',
                  border: '1px solid var(--border)',
                  marginBottom: 6,
                  fontSize: 12.5,
                }}
              >
                <div>
                  <strong>{b.connector_type}</strong>
                  <div style={{ fontSize: 11, color: 'var(--text-subtle)' }}>
                    {b.available_now}/{b.compatible_chargers} free · {b.active_sessions} charging ·{' '}
                    {b.queued_bookings} queued
                  </div>
                </div>
                <span
                  className={`badge ${
                    b.estimated_wait_minutes === 0
                      ? 'badge-green'
                      : b.estimated_wait_minutes > 0
                        ? 'badge-amber'
                        : 'badge-red'
                  }`}
                >
                  {b.estimated_wait_minutes === 0
                    ? 'Ready'
                    : b.estimated_wait_minutes > 0
                      ? `~${b.estimated_wait_minutes} min (${b.confidence})`
                      : 'Unavailable'}
                </span>
              </div>
            ))}
          </div>

          <div>
            <h3 className="section-title">Chargers & Slots</h3>
            {station.chargers.map((ch) => {
              const disabled = ch.status === 'FAULTY' || ch.status === 'OFFLINE'
              const isOpen = expandedChargerId === ch.id
              return (
                <div key={ch.id} className="charger-card">
                  <div className="charger-head">
                    <div className="charger-title">
                      Stall {ch.label} · {ch.connector_type}
                    </div>
                    <span className={`badge ${statusBadgeClass(ch.status)}`}>
                      {ch.status.replace('_', ' ')}
                    </span>
                  </div>
                  <div className="charger-meta">
                    {ch.max_kw} kW · ₹{ch.price_per_kwh}/kWh
                    {ch.open_fault_count > 0 && (
                      <span style={{ color: 'var(--red-text)', fontWeight: 600 }}>
                        {' '}
                        · {ch.open_fault_count} open fault{ch.open_fault_count > 1 ? 's' : ''}
                      </span>
                    )}
                  </div>
                  <div className="charger-actions">
                    <button
                      type="button"
                      className="btn btn-accent btn-sm"
                      disabled={disabled}
                      onClick={() => toggleSlots(ch.id)}
                    >
                      {isOpen ? 'Hide slots' : 'Book slot'}
                    </button>
                    <button
                      type="button"
                      className="btn btn-danger btn-sm"
                      onClick={() => onReportFault(ch, station)}
                    >
                      <AlertTriangle size={12} />
                      Report fault
                    </button>
                  </div>

                  {isOpen && (
                    <div className="slot-grid">
                      {loadingSlots && !slotsByCharger[ch.id] ? (
                        <div style={{ gridColumn: '1 / -1', fontSize: 12, color: 'var(--text-subtle)' }}>
                          Loading upcoming slots…
                        </div>
                      ) : (
                        (slotsByCharger[ch.id] || []).map((slot) => (
                          <button
                            key={slot.start_time}
                            type="button"
                            className="slot-btn"
                            disabled={!slot.available}
                            onClick={() => onPickSlot(ch, station, slot)}
                          >
                            {formatSlotTime(slot.start_time)}
                          </button>
                        ))
                      )}
                    </div>
                  )}
                </div>
              )
            })}
          </div>

          {station.recent_faults?.length > 0 && (
            <div>
              <h3 className="section-title">Recent Fault Reports</h3>
              {station.recent_faults.slice(0, 4).map((f) => (
                <div key={f.id} className="fault-item">
                  <div className="fault-item-head">
                    <span>{f.category.replace('_', ' ')}</span>
                    <span
                      className={`badge ${
                        f.status === 'RESOLVED' ? 'badge-green' : 'badge-amber'
                      }`}
                    >
                      {f.status}
                    </span>
                  </div>
                  {f.description && <div>{f.description}</div>}
                  {f.status !== 'RESOLVED' && f.status !== 'DISMISSED' && (
                    <div className="fault-votes">
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => onVoteFault(f.id, 'CONFIRM_BROKEN')}
                      >
                        <ThumbsDown size={11} />
                        Still broken ({f.confirm_votes})
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => onVoteFault(f.id, 'MARK_FIXED')}
                      >
                        <ThumbsUp size={11} />
                        Working now ({f.fixed_votes})
                      </button>
                    </div>
                  )}
                  {f.status === 'RESOLVED' && (
                    <div style={{ marginTop: 6, color: 'var(--green-text)', fontWeight: 600 }}>
                      <CheckCircle2 size={12} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                      Resolved
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </aside>
  )
}
