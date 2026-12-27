import { useEffect, useState } from 'react'
import { CheckCircle2, Clock, Navigation, QrCode, X } from 'lucide-react'
import { api } from '../api'

function formatCountdown(seconds) {
  const s = Math.max(0, Math.floor(seconds))
  const m = Math.floor(s / 60)
  const rem = s % 60
  return `${m}:${String(rem).padStart(2, '0')}`
}

function formatRange(startIso, endIso) {
  const fmt = (iso) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  return `${fmt(startIso)} – ${fmt(endIso)}`
}

export function BookingModal({ booking, station, onClose, onUpdated }) {
  const [current, setCurrent] = useState(booking)
  const [secondsLeft, setSecondsLeft] = useState(300)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [sessionInfo, setSessionInfo] = useState(null)

  useEffect(() => {
    setCurrent(booking)
  }, [booking])

  useEffect(() => {
    if (!current || current.status !== 'HELD' || !current.hold_expires_at) return undefined
    const tick = () => {
      const diff = (new Date(current.hold_expires_at).getTime() - Date.now()) / 1000
      setSecondsLeft(Math.max(0, Math.floor(diff)))
    }
    tick()
    const timer = setInterval(tick, 1000)
    return () => clearInterval(timer)
  }, [current])

  if (!current) return null

  const mapsUrl = station
    ? `https://www.google.com/maps/dir/?api=1&destination=${station.latitude},${station.longitude}`
    : null

  const handleConfirm = async () => {
    setBusy(true)
    setError('')
    try {
      const updated = await api.confirmBooking(current.id)
      setCurrent(updated)
      onUpdated?.(updated)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleCheckin = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await api.checkinBooking(current.id, {
        checkin_code: current.checkin_code,
        start_soc: 24,
        target_soc: 80,
      })
      setCurrent(res.booking)
      setSessionInfo(res)
      onUpdated?.(res.booking)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleCancel = async () => {
    setBusy(true)
    setError('')
    try {
      const updated = await api.cancelBooking(current.id)
      setCurrent(updated)
      onUpdated?.(updated)
      onClose()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3>
            {current.status === 'HELD' && 'Slot Held — Confirm Booking'}
            {current.status === 'CONFIRMED' && 'Booking Confirmed'}
            {current.status === 'CHECKED_IN' && 'Charging Session Active'}
          </h3>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <div style={{ fontSize: 13.5, color: 'var(--text-muted)', marginBottom: 8 }}>
          <strong>{current.station_name}</strong> · Stall {current.charger_label} (
          {current.connector_type})
          <div style={{ marginTop: 2 }}>{formatRange(current.start_time, current.end_time)}</div>
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        {current.status === 'HELD' && (
          <>
            <div className="countdown-box">
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <Clock size={16} />
                Hold expires in
              </span>
              <span style={{ fontSize: 20, fontVariantNumeric: 'tabular-nums' }}>
                {formatCountdown(secondsLeft)}
              </span>
            </div>
            <div style={{ fontSize: 12, color: 'var(--text-subtle)', marginBottom: 14 }}>
              Protected by our double-booking lock. Confirm before the timer reaches 0:00 or the
              slot releases automatically.
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              <button
                type="button"
                className="btn btn-accent"
                style={{ flex: 1 }}
                disabled={busy || secondsLeft === 0}
                onClick={handleConfirm}
              >
                {busy ? 'Confirming…' : 'Confirm Booking'}
              </button>
              <button
                type="button"
                className="btn btn-ghost"
                disabled={busy}
                onClick={handleCancel}
              >
                Release
              </button>
            </div>
          </>
        )}

        {current.status === 'CONFIRMED' && (
          <>
            <div className="pin-box">
              <QrCode size={40} color="#047857" />
              <div style={{ fontSize: 11.5, fontWeight: 700, color: 'var(--green-text)', marginTop: 6 }}>
                CHECK-IN PIN
              </div>
              <div className="pin-code">{current.checkin_code}</div>
              <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                10-minute grace window after slot start
              </div>
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
              <button
                type="button"
                className="btn btn-accent"
                style={{ flex: 1 }}
                disabled={busy}
                onClick={handleCheckin}
              >
                Check in & Start
              </button>
              {mapsUrl && (
                <a
                  href={mapsUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="btn btn-primary"
                  style={{ textDecoration: 'none' }}
                >
                  <Navigation size={14} />
                  Navigate
                </a>
              )}
              <button
                type="button"
                className="btn btn-danger"
                style={{ width: '100%' }}
                disabled={busy}
                onClick={handleCancel}
              >
                Cancel Booking
              </button>
            </div>
          </>
        )}

        {current.status === 'CHECKED_IN' && (
          <div className="alert alert-success">
            <CheckCircle2 size={15} style={{ verticalAlign: '-3px', marginRight: 6 }} />
            You are checked in! Live ETA updates are broadcasting to the map.
            {sessionInfo?.estimated_end_at && (
              <div style={{ marginTop: 6, fontWeight: 700 }}>
                Est. completion:{' '}
                {new Date(sessionInfo.estimated_end_at).toLocaleTimeString([], {
                  hour: '2-digit',
                  minute: '2-digit',
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
