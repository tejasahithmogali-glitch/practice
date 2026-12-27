import { useState } from 'react'
import { AlertTriangle, Camera, CheckCircle2, X } from 'lucide-react'
import { api } from '../api'

const CATEGORIES = [
  { id: 'WONT_START', label: "Won't start" },
  { id: 'BROKEN_CABLE', label: 'Broken cable' },
  { id: 'SCREEN_DEAD', label: 'Screen dead' },
  { id: 'BLOCKED_ICED', label: 'Blocked / ICEd' },
  { id: 'SLOW_CHARGING', label: 'Slow charging' },
  { id: 'OTHER', label: 'Other issue' },
]

export function FaultModal({ charger, station, onClose, onSubmitted }) {
  const [category, setCategory] = useState('WONT_START')
  const [description, setDescription] = useState('')
  const [photoName, setPhotoName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  if (!charger) return null

  const handleSubmit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      let photo_url = null
      if (photoName.trim()) {
        const presign = await api.presignUpload(photoName.trim())
        photo_url = presign.public_url
      }
      const res = await api.reportFault(charger.id, {
        category,
        description: description.trim() || null,
        photo_url,
      })
      setResult(res)
      onSubmitted?.(res)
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
          <h3 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <AlertTriangle size={18} color="#ef4444" />
            Report Faulty Charger
          </h3>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 14 }}>
          <strong>{station?.name}</strong> · Stall {charger.label} ({charger.connector_type})
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        {result ? (
          <>
            <div className="alert alert-success">
              <CheckCircle2 size={15} style={{ verticalAlign: '-3px', marginRight: 6 }} />
              <strong>{result.message}</strong>
              <div style={{ marginTop: 6, fontSize: 12 }}>
                Charger status: <strong>{result.charger_status}</strong> · Station reliability:{' '}
                <strong>{Math.round(result.station_reliability_score)}%</strong>
                {result.impacted_booking_count > 0 && (
                  <>
                    {' '}
                    · Impacted bookings alerted: <strong>{result.impacted_booking_count}</strong>
                  </>
                )}
              </div>
            </div>
            <button type="button" className="btn btn-primary" style={{ width: '100%' }} onClick={onClose}>
              Done
            </button>
          </>
        ) : (
          <form onSubmit={handleSubmit}>
            <div className="chip-grid">
              {CATEGORIES.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  className={`chip-btn ${category === c.id ? 'selected' : ''}`}
                  onClick={() => setCategory(c.id)}
                >
                  {c.label}
                </button>
              ))}
            </div>

            <div className="field">
              <label htmlFor="fault-desc">Details (optional)</label>
              <textarea
                id="fault-desc"
                rows={3}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="e.g., Screen froze after payment, latch won't lock…"
              />
            </div>

            <div className="field">
              <label htmlFor="fault-photo">
                <Camera size={12} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                Attach photo proof (optional — boosts verification)
              </label>
              <input
                id="fault-photo"
                type="file"
                accept="image/*"
                onChange={(e) => setPhotoName(e.target.files?.[0]?.name || '')}
              />
              {photoName && (
                <div style={{ fontSize: 11, color: 'var(--green-text)', marginTop: 4 }}>
                  Ready via presigned upload: {photoName}
                </div>
              )}
            </div>

            <button
              type="submit"
              className="btn btn-primary"
              style={{ width: '100%', background: 'var(--red)' }}
              disabled={busy}
            >
              {busy ? 'Submitting…' : 'Submit Fault Report'}
            </button>
          </form>
        )}
      </div>
    </div>
  )
}
