import { useEffect, useRef } from 'react'
import L from 'leaflet'

const BENGALURU_CENTER = [12.9716, 77.6412]

export function LiveMap({ stations, selectedId, onSelectStation }) {
  const containerRef = useRef(null)
  const mapRef = useRef(null)
  const markersRef = useRef(new Map())
  const didFitRef = useRef(false)

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return
    const map = L.map(containerRef.current, {
      center: BENGALURU_CENTER,
      zoom: 12,
      zoomControl: true,
    })
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap contributors',
    }).addTo(map)
    mapRef.current = map
    return () => {
      map.remove()
      mapRef.current = null
      markersRef.current.clear()
    }
  }, [])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    const activeIds = new Set(stations.map((s) => s.id))
    for (const [id, marker] of markersRef.current.entries()) {
      if (!activeIds.has(id)) {
        marker.remove()
        markersRef.current.delete(id)
      }
    }

    stations.forEach((st) => {
      const waitLabel =
        st.min_wait_minutes === 0
          ? 'Free'
          : st.min_wait_minutes !== null && st.min_wait_minutes > 0
            ? `${st.min_wait_minutes}m`
            : 'Down'
      const isSelected = st.id === selectedId
      const icon = L.divIcon({
        className: 'ev-pin-wrap',
        html: `<div class="ev-pin ${st.pin_color} ${isSelected ? 'selected' : ''}">
          <span>⚡</span>
          <span>${st.available_count}/${st.total_count}</span>
          <span>·</span>
          <span>${waitLabel}</span>
        </div>`,
        iconSize: [84, 30],
        iconAnchor: [42, 15],
      })

      const existing = markersRef.current.get(st.id)
      if (existing) {
        existing.setLatLng([st.latitude, st.longitude])
        existing.setIcon(icon)
        existing.setZIndexOffset(isSelected ? 1000 : 0)
      } else {
        const m = L.marker([st.latitude, st.longitude], {
          icon,
          zIndexOffset: isSelected ? 1000 : 0,
        })
          .addTo(map)
          .on('click', () => onSelectStation(st.id))
        markersRef.current.set(st.id, m)
      }
    })

    if (!didFitRef.current && stations.length > 0) {
      const bounds = L.latLngBounds(stations.map((s) => [s.latitude, s.longitude]))
      map.fitBounds(bounds.pad(0.28), { maxZoom: 13 })
      didFitRef.current = true
    }
  }, [stations, selectedId, onSelectStation])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !selectedId) return
    const st = stations.find((s) => s.id === selectedId)
    if (st) {
      map.panTo([st.latitude, st.longitude], { animate: true, duration: 0.45 })
    }
  }, [selectedId, stations])

  return (
    <div className="map-stage">
      <div ref={containerRef} style={{ width: '100%', height: '100%' }} />
      <div className="map-legend">
        <span className="legend-item">
          <span className="legend-dot" style={{ background: 'var(--green)' }} />
          Available
        </span>
        <span className="legend-item">
          <span className="legend-dot" style={{ background: 'var(--amber)' }} />
          Busy / Wait
        </span>
        <span className="legend-item">
          <span className="legend-dot" style={{ background: 'var(--red)' }} />
          Faulty / Down
        </span>
        <span className="legend-item">
          <span className="legend-dot" style={{ background: 'var(--grey)' }} />
          Reserved
        </span>
      </div>
    </div>
  )
}
