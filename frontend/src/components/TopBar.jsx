import { CalendarCheck, LogIn, LogOut, Search, Zap } from 'lucide-react'

export function TopBar({
  search,
  onSearchChange,
  connector,
  onConnectorChange,
  minKw,
  onMinKwChange,
  availableOnly,
  onAvailableOnlyChange,
  wsConnected,
  user,
  onOpenAuth,
  onLogout,
  onOpenBookings,
}) {
  return (
    <header className="topbar">
      <div className="brand">
        <div className="brand-mark">
          <Zap size={18} strokeWidth={2.5} />
        </div>
        <div>
          <div className="brand-title">VoltSlot</div>
          <div className="brand-sub">EV Charging Slot Finder</div>
        </div>
      </div>

      <div className="search-box">
        <Search size={15} />
        <input
          type="text"
          value={search}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Search station or area…"
        />
      </div>

      <div className="filter-group">
        <select
          className="filter-select"
          value={connector}
          onChange={(e) => onConnectorChange(e.target.value)}
          aria-label="Connector filter"
        >
          <option value="">All connectors</option>
          <option value="CCS2">CCS2 (DC Fast)</option>
          <option value="TYPE2">Type 2 (AC)</option>
          <option value="CHADEMO">CHAdeMO</option>
          <option value="GB_T">GB/T</option>
        </select>

        <select
          className="filter-select"
          value={minKw}
          onChange={(e) => onMinKwChange(e.target.value)}
          aria-label="Minimum power filter"
        >
          <option value="">Any speed</option>
          <option value="22">22+ kW</option>
          <option value="50">50+ kW Fast</option>
          <option value="100">100+ kW Ultra</option>
        </select>

        <button
          type="button"
          className={`toggle-chip ${availableOnly ? 'active' : ''}`}
          onClick={() => onAvailableOnlyChange(!availableOnly)}
        >
          Available now
        </button>
      </div>

      <div className="topbar-right">
        <span className={`live-pill ${wsConnected ? 'online' : 'offline'}`}>
          <span className="live-dot" />
          {wsConnected ? 'Live' : 'Reconnecting'}
        </span>

        {user ? (
          <>
            <button type="button" className="btn btn-ghost btn-sm" onClick={onOpenBookings}>
              <CalendarCheck size={14} />
              My Bookings
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={onLogout}
              title={`Signed in as ${user.email}`}
            >
              <LogOut size={14} />
              {user.name.split(' ')[0]}
            </button>
          </>
        ) : (
          <button type="button" className="btn btn-primary btn-sm" onClick={onOpenAuth}>
            <LogIn size={14} />
            Sign in
          </button>
        )}
      </div>
    </header>
  )
}
