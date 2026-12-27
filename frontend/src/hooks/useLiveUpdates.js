import { useEffect, useRef, useState } from 'react'

/**
 * Subscribes to Teja's FastAPI WebSocket (`WS /ws?tiles=...&stations=...`)
 * with automatic reconnection and ping heartbeat.
 */
export function useLiveUpdates({ tiles = [], stations = [], onEvent }) {
  const [connected, setConnected] = useState(false)
  const onEventRef = useRef(onEvent)
  onEventRef.current = onEvent

  const tilesKey = [...new Set(tiles)].sort().join(',')
  const stationsKey = [...new Set(stations)].sort().join(',')

  useEffect(() => {
    if (!tilesKey && !stationsKey) return undefined

    let ws = null
    let pingTimer = null
    let retryTimer = null
    let cancelled = false

    const apiBase = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')
    const explicitWs = (import.meta.env.VITE_WS_BASE_URL || '').replace(/\/$/, '')
    let wsOrigin
    if (explicitWs) {
      wsOrigin = explicitWs
    } else if (apiBase) {
      wsOrigin = apiBase.replace(/^http/, 'ws')
    } else {
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      wsOrigin = `${protocol}//${window.location.host}`
    }
    const params = new URLSearchParams()
    if (tilesKey) params.set('tiles', tilesKey)
    if (stationsKey) params.set('stations', stationsKey)
    const wsUrl = `${wsOrigin}/ws?${params.toString()}`

    const connect = () => {
      if (cancelled) return
      try {
        ws = new WebSocket(wsUrl)
      } catch {
        setConnected(false)
        retryTimer = setTimeout(connect, 4000)
        return
      }

      ws.onopen = () => {
        if (cancelled) return
        setConnected(true)
        pingTimer = setInterval(() => {
          if (ws?.readyState === WebSocket.OPEN) ws.send('ping')
        }, 20000)
      }

      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data)
          if (msg.event === 'pong' || msg.event === 'connected') return
          onEventRef.current?.(msg)
        } catch {
          // ignore malformed frames
        }
      }

      ws.onclose = () => {
        if (cancelled) return
        setConnected(false)
        if (pingTimer) clearInterval(pingTimer)
        retryTimer = setTimeout(connect, 3500)
      }

      ws.onerror = () => {
        ws?.close()
      }
    }

    connect()

    return () => {
      cancelled = true
      if (pingTimer) clearInterval(pingTimer)
      if (retryTimer) clearTimeout(retryTimer)
      ws?.close()
    }
  }, [tilesKey, stationsKey])

  return { connected }
}
