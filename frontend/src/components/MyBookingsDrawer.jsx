import { Calendar, X } from 'lucide-react'

function bookingBadge(status) {
  if (status === 'CONFIRMED' || status === 'CHECKED_IN') return 'badge-green'
  if (status === 'HELD') return 'badge-amber'
  return 'badge-grey'
}

export function MyBookingsDrawer({ bookings, onClose, onSelectBooking }) {
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" style={{ maxWidth: 480 }} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Calendar size={17} />
            My Bookings
          </h3>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        {bookings.length === 0 ? (
          <div style={{ fontSize: 13, color: 'var(--text-subtle)', padding: '16px 0' }}>
            No bookings yet. Pick a green or amber charger on the map to hold a slot.
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {bookings.map((b) => (
              <button
                key={b.id}
                type="button"
                className="station-card"
                onClick={() => onSelectBooking(b)}
              >
                <div className="station-card-top">
                  <div className="station-card-name">{b.station_name}</div>
                  <span className={`badge ${bookingBadge(b.status)}`}>{b.status}</span>
                </div>
                <div className="station-card-meta">
                  Stall {b.charger_label} ({b.connector_type}) ·{' '}
                  {new Date(b.start_time).toLocaleTimeString([], {
                    hour: '2-digit',
                    minute: '2-digit',
                  })}{' '}
                  –{' '}
                  {new Date(b.end_time).toLocaleTimeString([], {
                    hour: '2-digit',
                    minute: '2-digit',
                  })}
                </div>
                <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                  Check-in PIN: <strong>{b.checkin_code}</strong>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
