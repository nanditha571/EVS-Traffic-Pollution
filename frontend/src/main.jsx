import React, { createContext, useContext, useEffect, useMemo, useState } from "react";
import ReactDOM from "react-dom/client";
import axios from "axios";
import { BrowserRouter, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { CircleMarker, MapContainer, Marker, Pane, Popup, TileLayer, useMap } from "react-leaflet";
import L from "leaflet";
import {
  ArrowDownToLine, CalendarDays, Check, ChevronDown, Menu, Moon, RefreshCw, Sun,
  Upload, X
} from "lucide-react";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ComposedChart, Legend, Line,
  LineChart, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip,
  XAxis, YAxis
} from "recharts";
import "leaflet/dist/leaflet.css";
import "./styles.css";
import bengaluruDawn from "./bengaluru-dawn.webp";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
const api = axios.create({ baseURL: API_BASE });
const ThemeContext = createContext(null);
const NAV_ITEMS = [
  ["/", "Home"], ["/traffic", "Traffic"], ["/pollution", "Air Quality"],
  ["/compare", "Compare"], ["/correlation", "Correlation"], ["/hotspots", "Hotspots"], ["/datasets", "Datasets"],
  ["/reports", "Reports"], ["/about", "About"]
];
const CENTRE = [12.9716, 77.5946];
const DEFAULT_FILTERS = {
  mode: "real",
  location: "",
  start: "",
  end: "",
  interval: "auto"
};

function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(() => {
    const saved = localStorage.getItem("ecotraffic-theme");
    return saved || document.documentElement.dataset.theme || "light";
  });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("ecotraffic-theme", theme);
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", theme === "dark" ? "#0B1120" : "#F8FAFC");
  }, [theme]);
  const value = useMemo(() => ({ theme, setTheme, dark: theme === "dark" }), [theme]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

function useTheme() {
  return useContext(ThemeContext);
}

function useApi(path, params = {}) {
  const [state, setState] = useState({ data: null, loading: true, error: "" });
  const key = JSON.stringify(params);
  useEffect(() => {
    let active = true;
    setState({ data: null, loading: true, error: "" });
    api.get(path, { params }).then(response => {
      if (active) setState({ data: response.data, loading: false, error: "" });
    }).catch(error => {
      if (active) setState({ data: null, loading: false, error: error?.response?.data?.detail || error.message });
    });
    return () => { active = false; };
  }, [path, key]);
  return state;
}

function useStationHistory({ mode, location, start, end }) {
  const [result, setResult] = useState({});
  const [attempt, retry] = useState(0);
  const rangeDays = start && end
    ? Math.floor((Date.parse(`${end}T00:00:00Z`) - Date.parse(`${start}T00:00:00Z`)) / 86400000) + 1
    : 0;
  const rangeError = rangeDays > 366
    ? "OpenAQ/XKDR station history is limited to 366 days."
    : "";
  const key = mode === "real" && start && end && rangeDays > 0 && rangeDays <= 366
    ? JSON.stringify([location, start, end, attempt])
    : "";
  useEffect(() => {
    setResult({});
    if (!key) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const { data } = await api.post("/api/providers/station-history",
          { location, start, end }, { signal: controller.signal });
        if (!controller.signal.aborted) setResult({ key, data });
      } catch (error) {
        const detail = error.response?.data?.detail;
        if (!controller.signal.aborted) setResult({ key, error: typeof detail === "string" ? detail : error.message });
      }
    }, 600);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [key]);
  return { ...(key === result.key ? result : {}), loading: Boolean(key && key !== result.key),
    rangeError, retry: () => retry(n => n + 1) };
}

function StationStatus({ filters, setFilters, history }) {
  const dates = useApi("/api/providers/station-dates");
  if (filters.mode !== "real") return null;
  const { data, error, loading, retry } = history;
  const site = data?.stations[0];
  return <div className="station-status" role="status">
    <div>PM history can be requested through <strong>{dateLabel(dates.data?.through ?? bengaluruToday())}</strong> (IST). Coverage varies by station. No forecasts.</div>
    {data?.pollution.coverage_end
      ? <div>Latest usable PM day in this selection · <strong>{dateLabel(data.pollution.coverage_end)}</strong></div>
      : dates.data?.catalog_latest && <div>Latest PM reading in the saved Bengaluru OpenAQ catalog · {dateLabel(dates.data.catalog_latest)}</div>}
    {history.rangeError ? <div>{history.rangeError}</div> : !filters.start || !filters.end ? <>
      Choose both dates to load station history (up to 366 days).
      <button className="text-button" onClick={() => setFilters(f => ({ ...f, location: "Hebbal",
        start: "2023-10-25", end: "2023-12-25" }))}>Try Hebbal · Oct–Dec 2023</button>
    </> : loading ? "Loading station readings for the selected dates…" : null}
    {data && <>
      {site && (filters.location
        ? <div><strong>{site.name}</strong> · nearest station, {fmt(site.distance_km)} km from the study point.</div>
        : <div>Bengaluru · {data.stations.filter(s => s.source).length} reporting stations. Daily means weight each reporting station equally.</div>)}
      {!data.sources.length && <div>No station days met the 18-hour minimum for these dates. Try another period or All locations.</div>}
    </>}
    {(error || data?.warnings.length > 0) && <div>{error || data.warnings.join(" · ")} <button className="text-button" onClick={retry}>Retry</button></div>}
  </div>;
}

function StudyTools({ data }) {
  const [weather, setWeather] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const station = data.stations.length === 1 ? data.stations[0] : null;
  const start = data.daily[0].date, end = data.daily.at(-1).date;
  async function loadWeather() {
    setBusy(true);
    setError("");
    try {
      const response = await api.post("/api/providers/weather", {}, {
        params: { start, end, latitude: station.latitude, longitude: station.longitude }
      });
      setWeather(response.data);
    } catch (err) {
      const message = err.response?.data?.detail;
      setError(typeof message === "string" ? message : "Weather is unavailable. Try again.");
    } finally {
      setBusy(false);
    }
  }
  const rows = data.daily.map(row => ({ ...row, rain_mm: null, wind_kmh: null, ...weather?.days[row.date] }));
  const paired = rows.filter(row => row.pm25 != null && row.rain_mm != null);
  const groups = [true, false].map(wet => {
    const days = paired.filter(row => (row.rain_mm >= 1) === wet);
    return { group: wet ? "Wet · ≥ 1 mm" : "Dry or trace · < 1 mm", days: days.length,
      pm25: days.length ? days.reduce((sum, row) => sum + row.pm25, 0) / days.length : null };
  });
  function download() {
    const report = {
      start, end, timezone: "Asia/Kolkata", exported_at: new Date().toISOString(),
      pm_units: "µg/m³", min_hours_per_station_day: 18,
      methodology: "Daily means across reporting stations. Period means across available days. Missing values are null. Independent of traffic.",
      attribution: { OpenAQ: "CPCB via https://openaq.org", XKDR: "CPCB via India Air Quality Database, XKDR Forum, https://doi.org/10.5281/zenodo.24869180 (CC BY 4.0)" },
      ...data, daily: weather ? rows : data.daily,
      weather: weather ? { source: "ECMWF ERA5 via https://open-meteo.com (CC BY 4.0)",
        latitude: weather.latitude, longitude: weather.longitude, wet_day_min_mm: 1, comparison: groups } : null
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `ecotraffic-${start}-${end}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <div className="station-status">
    <button className="text-button" onClick={download}><ArrowDownToLine size={15}/>Download study data · JSON</button>
    {!station ? <span>Choose a single locality to compare PM2.5 with rainfall.</span> :
      !weather && <button className="text-button" disabled={busy} onClick={loadWeather}>{busy ? "Loading weather…" : "Compare wet and dry days"}</button>}
    {error && <p role="alert">{error}</p>}
    {weather && <>
      <h3>PM2.5 on wet and dry days</h3>
      <p>{paired.length} of {rows.length} dates have both rainfall and PM2.5. Regional weather estimates use the nearest available ERA5 grid cell (about 25 km) via <a href="https://open-meteo.com/en/docs/historical-weather-api">Open-Meteo</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>). Recent days may be missing.</p>
      <DataTable rows={groups} columns={[["group","Rainfall"],["days","Paired days"],["pm25","Mean PM2.5 · µg/m³"]]}/>
      <p>{groups.some(g => !g.days) ? "Both groups need observations for a comparison." : "Other conditions can affect these averages. The difference cannot establish a cause."}</p>
      <details><summary>Daily rainfall, wind and PM2.5</summary>
        <DataTable rows={rows} columns={[["date","Date (IST)"],["rain_mm","Rain · mm"],["wind_kmh","Mean wind · km/h"],["pm25","PM2.5 · µg/m³"]]}/>
      </details>
    </>}
  </div>;
}

function StationTrends({ data, tokens, field }) {
  const label = p => p === "pm25" ? "PM2.5" : "PM10";
  return <Section title="Station particulate trends" note="Daily means in µg/m³ · Bengaluru local time · at least 18 hours per pollutant. Gaps show missing or incomplete days.">
    <div className="chart-area"><ResponsiveContainer width="100%" height="100%">
      <LineChart data={data.daily} margin={{ top: 10, right: 20, bottom: 5 }}>
        <CartesianGrid stroke={tokens.grid} vertical={false}/>
        <XAxis dataKey="date" tickFormatter={dateLabel} minTickGap={30} tick={{fill:tokens.text,fontSize:11}}/>
        <YAxis tick={{fill:tokens.text,fontSize:11}}/>
        <Tooltip formatter={(value, name, item) => [fmt(value) + " µg/m³ · " + item.payload[item.dataKey+"_source"], name]}
          contentStyle={{background:tokens.tooltip,borderColor:tokens.border}}/>
        <Legend/>
        {(field ? [field] : ["pm25","pm10"]).map(p => <Line key={p} dataKey={p} name={label(p)}
          stroke={tokens[p]} strokeWidth={2} dot={{r:2}} connectNulls={false} isAnimationActive={false}/>)}
      </LineChart>
    </ResponsiveContainer></div>
    <div className="station-status">
      <p>CPCB monitoring network via {data.sources.includes("OpenAQ") && <a href="https://explore.openaq.org/#11.22/12.9757/77.564">OpenAQ</a>}
        {data.sources.length > 1 && " and "}
        {data.sources.includes("XKDR") && <><a href="https://airquality.xkdr.org/">India Air Quality Database, XKDR Forum</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>)</>}.
        {" "}Preliminary readings averaged independently of traffic. OpenAQ takes priority for each station, day and pollutant.</p>
      <StudyTools data={data}/>
      <details><summary>Daily values and missing dates · {data.daily.length} days</summary>
        <DataTable rows={data.daily} columns={[[ "date","Date (IST)"],["pm25","PM2.5"],["pm25_source","Source"],["pm10","PM10"],["pm10_source","Source"]]}/>
      </details>
      <details><summary>Station averages and coverage · {data.stations.length} stations</summary>
        <DataTable rows={data.stations} columns={[["name","Station"],["source","Source"],["pm25","PM2.5"],["pm25_days","Days"],["pm10","PM10"],["pm10_days","Days"]]}/>
      </details>
    </div>
  </Section>;
}

function queryParams(filters) {
  return {
    location: filters.location || undefined,
    start: filters.start || undefined,
    end: filters.end ? `${filters.end}T23:59:59.999999` : undefined,
    mode: filters.mode || "real"
  };
}

function ProjectLogo() {
  return <svg className="project-logo" viewBox="0 0 42 42" role="img" aria-label="EcoTraffic">
    <path d="M21 3.5c-8.6 0-15.5 6.7-15.5 15 0 9.9 12.2 19.1 14.2 20.5a2.1 2.1 0 0 0 2.6 0c2-1.4 14.2-10.6 14.2-20.5 0-8.3-6.9-15-15.5-15Z" fill="var(--green-soft)" stroke="var(--green)" strokeWidth="1.7"/>
    <path d="M10.5 25.8c5.8-1.8 9.1-4.9 12.8-10.3 2.5 4 5.3 6.2 9.3 7.5" fill="none" stroke="var(--green)" strokeWidth="3.1" strokeLinecap="round"/>
    <path d="M22.3 18.4 18.7 24m7.9-2.7-3.1 4.8" stroke="var(--surface)" strokeWidth="1.5" strokeLinecap="round"/>
    <path d="M23.7 11.6c-4.4.4-7.5 2.8-8.1 6.6 4.3-.1 7.5-2.2 8.1-6.6Z" fill="var(--green)" opacity=".85"/>
  </svg>;
}

function Header({ menuOpen, setMenuOpen }) {
  const { theme, setTheme } = useTheme();
  const location = useLocation();
  useEffect(() => setMenuOpen(false), [location.pathname, setMenuOpen]);
  return <header className="topbar">
    <div className="topbar-inner">
      <NavLink className="wordmark" to="/" aria-label="EcoTraffic home">
        <ProjectLogo/><span className="wordmark-text"><span>Eco</span><strong>Traffic</strong></span>
      </NavLink>
      <button className="mobile-menu icon-button" aria-label={menuOpen ? "Close navigation" : "Open navigation"} onClick={() => setMenuOpen(!menuOpen)}>
        {menuOpen ? <X size={19}/> : <Menu size={19}/>}
      </button>
      <nav className={menuOpen ? "main-nav is-open" : "main-nav"} aria-label="Main navigation">
        {NAV_ITEMS.map(([to, label]) => <NavLink key={to} to={to} end={to === "/"}>{label}</NavLink>)}
      </nav>
      <button className="theme-toggle icon-button" aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
        title={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
        onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
        {theme === "dark" ? <Sun size={18}/> : <Moon size={18}/>}
      </button>
    </div>
  </header>;
}

function PageShell({ menuOpen, setMenuOpen, children }) {
  return <><Header menuOpen={menuOpen} setMenuOpen={setMenuOpen}/><main className="site-main">{children}</main></>;
}

function PageHeading({ eyebrow, title, description, actions }) {
  return <div className="page-heading">
    <div><p className="eyebrow">{eyebrow || "ECOTRAFFIC · BENGALURU"}</p><h1>{title}</h1>{description && <p className="page-description">{description}</p>}</div>
    {actions && <div className="heading-actions">{actions}</div>}
  </div>;
}

function bengaluruToday() {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
}

function FilterToolbar({ filters, setFilters, locations }) {
  const [draft, setDraft] = useState(filters);
  const [validationError, setValidationError] = useState("");
  const dateLimit = draft.mode === "real" ? bengaluruToday() : undefined;
  useEffect(() => {
    setDraft(filters);
    setValidationError("");
  }, [filters.mode, filters.location, filters.start, filters.end, filters.interval]);
  const change = (key, value) => setDraft(current => ({ ...current, [key]: value }));
  const apply = () => {
    if (draft.start && draft.end && draft.start > draft.end) {
      setValidationError("The start date must be on or before the end date.");
      return;
    }
    if (dateLimit && (draft.start > dateLimit || draft.end > dateLimit)) {
      setValidationError("Real-data dates cannot be later than today in Asia/Kolkata.");
      return;
    }
    setValidationError("");
    setFilters({ ...filters, ...draft });
  };
  const resetFilters = () => {
    setValidationError("");
    setFilters(DEFAULT_FILTERS);
  };
  return <div>
    <div className="filter-toolbar">
    <label className="filter-field"><span>Dataset mode</span><select value={draft.mode} onChange={event => change("mode", event.target.value)}>
      <option value="real">Real Data</option><option value="demonstration">Demonstration</option>
    </select></label>
    <label className="filter-field"><span>Location</span><select value={draft.location} onChange={event => change("location", event.target.value)}>
      <option value="">All locations</option>{locations.map(item => <option key={item.location_id} value={item.location_name}>{item.location_name}</option>)}
    </select></label>
    <label className="filter-field date-field"><span><CalendarDays size={13}/> From</span><input type="date" max={dateLimit} value={draft.start} onChange={event => change("start", event.target.value)}/></label>
    <label className="filter-field date-field"><span><CalendarDays size={13}/> To</span><input type="date" max={dateLimit} value={draft.end} onChange={event => change("end", event.target.value)}/></label>
    <button className="solid-button" onClick={apply}>Analyze Data</button>
    <button className="text-button reset-button" onClick={resetFilters}><RefreshCw size={14}/> Reset</button>
    </div>
    {validationError && <p className="method-note" role="alert">{validationError}</p>}
  </div>;
}

function DataModeNotice({ mode, observations }) {
  const message = mode === "demonstration"
    ? "Demonstration mode may include unverified public traffic and synthetic pollution; do not interpret its results as real environmental findings."
    : observations == null || observations === 0
      ? "Real Data mode excludes synthetic and unverified records. No verified measured traffic–pollution matches are currently available."
      : "Real Data mode includes only verified measured traffic–pollution matches. Synthetic and unverified records are excluded.";
  return <div className={`data-notice ${mode === "demonstration" ? "notice-demo" : ""}`}>
    <span className="notice-mark" aria-hidden="true"/><span>{message}</span>
  </div>;
}

function StateMessage({ loading, error, empty, children }) {
  if (loading) return <div className="state-message">Loading observations…</div>;
  if (error) return <div className="state-message state-error" role="alert">{error}</div>;
  if (empty) return <div className="state-message">No observations are available for the selected filters.</div>;
  return children;
}

function Section({ title, note, action, className = "", children }) {
  return <section className={`section ${className}`}>
    <div className="section-heading"><div><h2>{title}</h2>{note && <p>{note}</p>}</div>{action}</div>
    {children}
  </section>;
}

function Metric({ label, value, unit, detail, primary = false }) {
  const displayValue = value == null || value === "—" ? "N/A" : value;
  return <div className={primary ? "metric metric-primary" : "metric metric-compact"}>
    <div className="metric-label">{label}</div><div className="metric-value">{displayValue}{unit && <>{" "}<span>{unit}</span></>}</div>
    {detail && <div className="metric-detail">{detail}</div>}
  </div>;
}

function fmt(value, digits = 2) {
  return value == null || !Number.isFinite(Number(value)) ? "—" : Number(value).toLocaleString(undefined, { maximumFractionDigits: digits });
}

function dateLabel(value) {
  if (!value) return "—";
  const parsed = new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? value + "T00:00:00" : value);
  return Number.isNaN(parsed.valueOf()) ? value : parsed.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function useChartTokens() {
  const { dark } = useTheme();
  return dark
    ? { text: "#94A3B8", grid: "#253349", tooltip: "#111827", border: "#253349", traffic: "#60A5FA", pm25: "#34D399", pm10: "#FBBF24", green: "#34D399" }
    : { text: "#64748B", grid: "#E2E8F0", tooltip: "#FFFFFF", border: "#E2E8F0", traffic: "#2563EB", pm25: "#047857", pm10: "#D97706", green: "#047857" };
}

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return <div className="chart-tooltip"><strong>{label}</strong>{payload.map(item => <div key={item.dataKey} style={{ color: item.color }}>
    {item.name}: {fmt(item.value)}{item.dataKey === "vehicle_count" ? " source units" : " µg/m³"}
  </div>)}</div>;
}

function TrendChart({ data, tokens, compact = false }) {
  const [hidden, setHidden] = useState({});
  if (!data?.length) return <div className="chart-empty">No trend data for this selection.</div>;
  return <div className={compact ? "chart-area chart-compact" : "chart-area"}>
    <ResponsiveContainer width="100%" height="100%">
      <ComposedChart data={data} margin={{ top: 8, right: 12, bottom: 4, left: 0 }}>
        <CartesianGrid stroke={tokens.grid} strokeDasharray="2 5" vertical={false}/>
        <XAxis dataKey="date" tick={{ fill: tokens.text, fontSize: 11 }} tickLine={false} axisLine={{ stroke: tokens.grid }} minTickGap={30} tickFormatter={value => dateLabel(value)}/>
        <YAxis yAxisId="traffic" orientation="left" tick={{ fill: tokens.text, fontSize: 11 }} tickLine={false} axisLine={false} width={58} tickFormatter={value => `${Math.round(value / 1000)}k`} label={{ value: "Traffic volume · source units", angle: -90, position: "insideLeft", fill: tokens.text, fontSize: 10 }}/>
        <YAxis yAxisId="pollution" orientation="right" tick={{ fill: tokens.text, fontSize: 11 }} tickLine={false} axisLine={false} width={52} label={{ value: "µg/m³", angle: 90, position: "insideRight", fill: tokens.text, fontSize: 10 }}/>
        <Tooltip content={<ChartTooltip tokens={tokens}/>} cursor={{ stroke: tokens.grid, strokeDasharray: "3 3" }}/>
        <Legend verticalAlign="top" align="right" height={28} onClick={item => setHidden(current => ({ ...current, [item.dataKey]: !current[item.dataKey] }))} wrapperStyle={{ color: tokens.text, fontSize: 11, cursor: "pointer" }}/>
        {!hidden.vehicle_count && <Line yAxisId="traffic" type="monotone" dataKey="vehicle_count" name="Traffic (source units)" stroke={tokens.traffic} strokeWidth={2} dot={false} activeDot={{ r: 4 }}/>}
        {!hidden.pm25 && <Line yAxisId="pollution" type="monotone" dataKey="pm25" name="PM2.5 (µg/m³)" stroke={tokens.pm25} strokeWidth={2} dot={false} activeDot={{ r: 4 }}/>}
        {!hidden.pm10 && <Line yAxisId="pollution" type="monotone" dataKey="pm10" name="PM10 (µg/m³)" stroke={tokens.pm10} strokeWidth={2} dot={false} activeDot={{ r: 4 }}/>}
      </ComposedChart>
    </ResponsiveContainer>
  </div>;
}

function regressionPoints(rows, key) {
  const pairs = rows.map(row => [Number(row.vehicle_count), Number(row[key])]).filter(pair => Number.isFinite(pair[0]) && Number.isFinite(pair[1]));
  if (pairs.length < 2) return [];
  const meanX = pairs.reduce((sum, pair) => sum + pair[0], 0) / pairs.length;
  const meanY = pairs.reduce((sum, pair) => sum + pair[1], 0) / pairs.length;
  const denominator = pairs.reduce((sum, pair) => sum + (pair[0] - meanX) ** 2, 0);
  if (denominator === 0) return [];
  const slope = pairs.reduce((sum, pair) => sum + (pair[0] - meanX) * (pair[1] - meanY), 0) / denominator;
  const intercept = meanY - slope * meanX;
  const xs = pairs.map(pair => pair[0]);
  const min = Math.min(...xs), max = Math.max(...xs);
  return [{ vehicle_count: min, [key]: slope * min + intercept }, { vehicle_count: max, [key]: slope * max + intercept }];
}

function ScatterPlot({ rows, pollutant, tokens, height = 265 }) {
  const key = pollutant === "pm10" ? "pm10" : "pm25";
  const points = (rows || []).filter(row => Number.isFinite(Number(row.vehicle_count)) && Number.isFinite(Number(row[key])));
  const trend = regressionPoints(points, key);
  if (!points.length) return <div className="chart-empty">No matched observations for the selected pollutant.</div>;
  return <div className="chart-area" style={{ height }}>
    <ResponsiveContainer width="100%" height="100%">
      <ScatterChart margin={{ top: 12, right: 15, bottom: 18, left: 3 }}>
        <CartesianGrid stroke={tokens.grid} strokeDasharray="2 5"/>
        <XAxis type="number" dataKey="vehicle_count" name="Traffic volume (source units)" tick={{ fill: tokens.text, fontSize: 10 }} tickLine={false} axisLine={{ stroke: tokens.grid }} tickFormatter={value => `${Math.round(value / 1000)}k`} label={{ value: "Traffic volume (source units; unit unspecified)", position: "insideBottom", offset: -9, fill: tokens.text, fontSize: 10 }}/>
        <YAxis type="number" dataKey={key} name={`${key === "pm25" ? "PM2.5" : "PM10"} (µg/m³)`} tick={{ fill: tokens.text, fontSize: 10 }} tickLine={false} axisLine={false} width={47} label={{ value: "µg/m³", angle: -90, position: "insideLeft", fill: tokens.text, fontSize: 10 }}/>
        <Tooltip cursor={{ strokeDasharray: "3 3", stroke: tokens.grid }} contentStyle={{ background: tokens.tooltip, borderColor: tokens.border, color: "var(--text)" }} formatter={(value, name) => [fmt(value), name]}/>
        <Scatter name="Matched observations" data={points} fill={tokens.traffic} fillOpacity={0.5} r={3}/>
        {trend.length === 2 && <Scatter name="Least-squares fit" data={trend} dataKey={key} line={{ stroke: tokens.pm25, strokeWidth: 2 }} shape={() => <g/>} legendType="line" isAnimationActive={false}/>}
      </ScatterChart>
    </ResponsiveContainer>
  </div>;
}

function correlationInterpretation(value) {
  if (value == null || !Number.isFinite(Number(value))) return "Not enough valid observations";
  const magnitude = Math.abs(Number(value));
  if (magnitude < 0.1) return "No meaningful correlation";
  const degree = magnitude < 0.3 ? "Weak" : magnitude < 0.5 ? "Moderate" : magnitude < 0.7 ? "Strong" : "Very strong";
  return `${degree} ${Number(value) < 0 ? "negative" : "positive"}`;
}

function MapReset({ setFilters }) {
  const map = useMap();
  return <div className="leaflet-top leaflet-right map-control"><button className="map-reset" onClick={() => {
    map.setView(CENTRE, 11);
    setFilters(current => ({ ...current, location: "" }));
  }}>Reset view</button></div>;
}

function mapIcon(hotspot, dark) {
  return L.divIcon({
    className: "map-marker-shell",
    html: `<span class="map-marker ${hotspot ? "is-hotspot" : ""} ${dark ? "dark-marker" : ""}"></span>`,
    iconSize: [18, 18],
    iconAnchor: [9, 9]
  });
}

function StudyMap({ locations, comparison, hotspots, filters, setFilters, tokens, dark, compact = false, stations = [] }) {
  const statsByName = new Map((comparison || []).map(item => [item.location_name, item]));
  const hotNames = new Set((hotspots || []).map(item => item.location_name));
  const plotted = (locations || []).filter(item => item.latitude != null && item.longitude != null && Number.isFinite(Number(item.latitude)) && Number.isFinite(Number(item.longitude)));
  if (!plotted.length) return <div className="map-unavailable">Map unavailable: no study locations have coordinates in the current data.</div>;
  return <div className={`study-map ${compact ? "study-map-compact" : ""}`}>
    <MapContainer center={CENTRE} zoom={11} scrollWheelZoom className="leaflet-map" zoomControl={!compact}>
      <MapReset setFilters={setFilters}/>
      <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url={dark ? "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png" : "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"}/>
      {plotted.map(item => {
        const stats = statsByName.get(item.location_name) || {};
        const isHot = hotNames.has(item.location_name);
        return <Marker key={item.location_id} position={[Number(item.latitude), Number(item.longitude)]} icon={mapIcon(isHot, dark)}
          eventHandlers={{ click: () => setFilters(current => ({ ...current, location: item.location_name })) }}>
          <Popup>
            <div className="map-popup"><strong>{item.location_name}</strong>
              {filters.mode === "demonstration"
                ? <>
                  <span>Mean demonstration traffic volume: {fmt(stats.vehicle_count)} source units</span>
                  <span>Mean PM2.5: {fmt(stats.pm25)} µg/m³</span>
                  <span>Mean PM10: {fmt(stats.pm10)} µg/m³</span>
                  <span>Matched observations: {fmt(stats.observations, 0)}</span>
                </>
                : <>
                  <span>Study point · station readings use separate coordinates.</span>
                </>}
              <span>Selected dates: {filters.start || "all"} – {filters.end || "all"}</span>
              {filters.mode === "demonstration" && <span>{isHot ? "Joint traffic and PM2.5 hotspot" : "No joint traffic and PM2.5 flag"}</span>}
            </div>
          </Popup>
        </Marker>;
      })}
      <Pane name="pm-stations" style={{zIndex: 610}}>
      {stations.filter(s => s.source).map(s => <CircleMarker key={s.name + s.latitude} center={[s.latitude,s.longitude]}
        radius={s.pm25_hotspot ? 12 : 8} pathOptions={{ color: "white", weight: 2, fillColor: s.pm25_hotspot ? "#b62259" : "#007e69", fillOpacity: 0.95 }}>
        <Popup><div className="map-popup"><strong>{s.name}</strong><span>{s.source} · {filters.start} – {filters.end}</span>
          {s.pm25_hotspot && <strong>Relative PM2.5 hotspot</strong>}
          {s.comparison_mean != null && <span>PM2.5 on shared days · {fmt(s.comparison_mean)} µg/m³</span>}
          <span>PM2.5 · {fmt(s.pm25)} µg/m³ · {s.pm25_days} days</span>
          <span>PM10 · {fmt(s.pm10)} µg/m³ · {s.pm10_days} days</span></div></Popup>
      </CircleMarker>)}
      </Pane>
    </MapContainer>
    <div className="map-legend"><span><i className="legend-dot"/> Study location</span>
      {filters.mode === "demonstration" && hotNames.size > 0 && <span><i className="legend-dot hotspot-dot"/> Traffic + PM2.5 hotspot</span>}
      {stations.some(s=>s.pm25_hotspot) && <span><i className="legend-dot" style={{background:"#b62259"}}/> Relative PM2.5 hotspot</span>}
      {stations.some(s=>s.source) && <span><i className="legend-dot" style={{background:"#007e69"}}/> PM station</span>}</div>
    <p className="map-caption">Select a point for measurements. Study points and monitoring stations use their own coordinates. <NavLink to="/hotspots">Compare PM2.5 across Bengaluru stations</NavLink></p>
  </div>;
}

function InsightList({ summary, correlation, locations, hotspots, sourceNotice }) {
  const ranked = [...(locations || [])].filter(item => Number.isFinite(Number(item.pm25))).sort((a, b) => Number(b.pm25) - Number(a.pm25));
  const items = [];
  if (summary?.average_pm25 != null && summary?.average_pm10 != null) {
    items.push({ label: "Mean particulate concentration", text: `PM2.5 ${fmt(summary.average_pm25)} and PM10 ${fmt(summary.average_pm10)} µg/m³ across the selected observations.` });
  }
  if (correlation?.pearson != null) {
    items.push({ label: "Traffic–PM2.5 association", text: `${correlationInterpretation(correlation.pearson)} (Pearson r = ${fmt(correlation.pearson, 4)}); association is not evidence of causation.` });
  }
  if (ranked.length) items.push({ label: "Highest location mean", text: `${ranked[0].location_name} has the highest observed PM2.5 mean in this filtered comparison (${fmt(ranked[0].pm25)} µg/m³).` });
  if (hotspots?.length) items.push({ label: "Relative hotspots", text: `${hotspots.length} periods meet the configured traffic and PM2.5 percentile thresholds. These are not regulatory alerts.` });
  if (sourceNotice) items.push({ label: "Data limitation", text: sourceNotice });
  return <ul className="insight-list">{items.map(item => <li key={item.label}><strong>{item.label}</strong><p>{item.text}</p></li>)}</ul>;
}

function CityLink() {
  return <NavLink className="solid-button link-button" to="/compare">Compare local traffic and pollution →</NavLink>;
}

function CityComparison() {
  const [filters,setFilters] = useState({start:"2022-11-01",end:"2023-02-14",pollutant:"pm25"});
  const query = filters;
  const queryKey = query ? `${query.start}|${query.end}|${query.pollutant}` : "";
  const archiveRangeSupported = Boolean(query && query.start <= query.end &&
    query.start >= "2019-12-30" && query.end <= "2023-02-14");
  const [state, setState] = useState({});
  const tokens = useChartTokens();
  useEffect(() => {
    if (!query || !archiveRangeSupported || filters.location) {
      setState({});
      return undefined;
    }
    const controller = new AbortController();
    api.post("/api/providers/city-comparison", {}, {params:query, signal:controller.signal})
      .then(({data}) => { if (!controller.signal.aborted) setState({queryKey, data}); })
      .catch(e => { if (!controller.signal.aborted) setState({queryKey, error:e.response?.data?.detail || e.message}); });
    return () => controller.abort();
  }, [queryKey, filters.location, archiveRangeSupported]);
  const {data, error} = !filters.location && archiveRangeSupported &&
    state.queryKey === queryKey ? state : {};
  const pm = query.pollutant === "pm25" ? "PM2.5" : "PM10";
  const pairs = data?.rows.filter(r=>r.pm != null && r.congestion != null) || [];
  return <div className="page-content">
    <PageHeading title="Bengaluru citywide congestion" description="Archived travel delay · 30 Dec 2019 to 14 Feb 2023. Choose up to 366 days."/>
    <form className="filter-toolbar" onSubmit={e=>{e.preventDefault();setFilters(Object.fromEntries(new FormData(e.currentTarget)))}}>
      {["start","end"].map(k=><label key={k} className="filter-field">{k}<input type="date" name={k} required defaultValue={filters[k]} min="2019-12-30" max="2023-02-14"/></label>)}
      <label className="filter-field">Pollutant<select name="pollutant"><option value="pm25">PM2.5</option><option value="pm10">PM10</option></select></label>
      <button className="solid-button">Compare dates</button></form>
    {!filters.location && query && !archiveRangeSupported && <p className="method-note">The selected dates are outside the archive's documented range or are invalid. No archived city comparison was requested.</p>}
    {!query && <p className="method-note">Select a start and end date within the archive's documented period to load this supplementary comparison.</p>}
    {!archiveRangeSupported ? null : error ? <p role="alert">{String(error)}</p> : !data ? <p role="status">Loading traffic and station records…</p> : <>
      <h2>{dateLabel(query.start)} – {dateLabel(query.end)} · {pm}</h2>
      <p>{data.rows.length} dates selected · {data.traffic_days} with traffic · {data.stations.length} eligible monitors · <strong>{data.matched} paired days</strong></p>
      {data.matched * 2 < data.rows.length && <p className="data-notice">More than half the dates were excluded. Results may not represent the full period.</p>}
      <div className="secondary-metrics">
        <Metric label="Mean congestion" value={fmt(data.mean_congestion)} unit="%" detail="Paired days"/>
        <Metric label={"Mean " + pm} value={fmt(data.mean_pm)} unit="µg/m³" detail="Paired days"/>
        <Metric label="Pearson r" value={fmt(data.pearson,3)} detail="Linear association"/>
        <Metric label="Spearman ρ" value={fmt(data.spearman,3)} detail="Rank association"/>
      </div>
      {data.pearson == null && <p role="status">Correlation needs seven paired days and variation in both measures. Try another period.</p>}
      {pairs.length > 0 && <Section title={"Congestion and " + pm} note="Each point is one paired day. Hover for its date and values.">
        <ResponsiveContainer width="100%" height={310}><ScatterChart margin={{top:15,right:22,bottom:25,left:18}}>
          <CartesianGrid stroke={tokens.grid}/>
          <XAxis type="number" dataKey="congestion" label={{value:"Travel delay (%)", position:"bottom"}}/>
          <YAxis type="number" dataKey="pm" label={{value:pm+" (µg/m³)",angle:-90,position:"insideLeft"}}/>
          <Tooltip content={({active,payload})=>{const r=payload?.[0]?.payload;return active && r ? <div style={{background:tokens.tooltip,padding:12}}>{r.date} · {r.congestion}% · {fmt(r.pm)} µg/m³</div> : null;}}/>
          <Scatter data={pairs} fill={tokens.pm25} isAnimationActive={false}/>
        </ScatterChart></ResponsiveContainer>
      </Section>}
      <Section title="Evidence and calculation">
        <div className="station-status">
          <p>We match the published Bengaluru dates to CPCB local days. Each monitor needs 18 hourly readings on at least 75% of dates with traffic. We average the same group of at least three monitors each day, with equal weights. If any monitor is missing, that day is excluded. The monitor group can change when you change dates.</p>
          <p>These monitors sample parts of the city. Weather, seasonal patterns, lockdowns and other emissions can influence the association. It cannot establish how much pollution traffic caused.</p>
          <details><summary>Eligible monitors ({data.stations.length})</summary>{data.stations.map(s=><div key={s}>{s}</div>)}</details>
          <details><summary>Daily values and excluded dates</summary><DataTable rows={data.rows.map(r=>({...r,status:r.pm!=null && r.congestion!=null?"Paired":"Excluded"}))} columns={[["date","Date"],["congestion","Delay · %"],["pm",pm+" · µg/m³"],["status","Calculation"]]}/></details>
        </div>
      </Section>
    </>}
    <p>Sources · <a href="https://github.com/ActiveConclusion/COVID19_mobility/blob/8c043881e302463d5c6bb15a56cbf663136b2b97/tomtom_reports/tomtom_trafic_index.csv">TomTom Traffic Index archived by ActiveConclusion</a> · CPCB via <a href="https://airquality.xkdr.org/">India Air Quality Database, XKDR Forum</a> (CC BY 4.0).</p>
  </div>;
}

function RoadSurvey({ survey, setFilters, compact = false }) {
  if (!survey) return null;
  const hasSites = survey.rows.length > 0;
  const apply = () => setFilters(f => ({ ...f, location: survey.route_count ? f.location : "",
    start: "2024-08-01", end: "2024-08-31" }));
  const rows = [...survey.rows].sort((a, b) => b.total - a.total);
  return <Section title="August 2024 Road Traffic Survey - Supplementary Vehicle Count Dataset" note="Bengaluru North-South corridor survey">
    <div className="station-status">
      {!hasSites ? <>
        <p>{survey.route_count ? "The survey gives the month only. Select all of August 2024 to see counts on these routes."
          : "No surveyed route names this locality. Switch to all nine sites to explore the survey."}</p>
        <button className="text-button" onClick={apply}>{survey.route_count ? "Show August 2024 counts" : "Show all roads · August 2024"}</button>
      </> : <>
        <p><strong>{fmt(survey.mean)} vehicles per site in 24 hours</strong> · equal-weight mean across {rows.length} surveyed {rows.length === 1 ? "site" : "sites"}, both directions.</p>
        {compact ? <NavLink to="/traffic">Compare roads and directions →</NavLink>
          : <div className="survey-roads">{rows.map(r => <article key={r.id}>
            <strong>{r.road}</strong><span>{fmt(r.total,0)} vehicles / 24 h</span>
            <meter aria-label={r.road + " count relative to the busiest selected road"} min={0} max={rows[0].total} value={r.total}/>
            <small>{r.direction} · {fmt(r.forward,0)} &nbsp; | &nbsp; Reverse · {fmt(r.reverse,0)}</small>
          </article>)}</div>}
      </>}
      <p><a href={survey.source}>Project report · Tables 52 and 54</a> lists 24-hour counts including non-motorised vehicles. The locality filter uses named route endpoints. Counts describe individual road sites. Exact days are unknown, so these counts cannot be paired with daily PM.</p>
    </div>
  </Section>;
}

function Overview({ filters, setFilters, locations }) {
  const params = queryParams(filters);
  const summary = useApi("/api/dashboard/summary", params);
  const independent = useApi("/api/dashboard/independent", params);
  const history = useStationHistory(filters);
  const stationData = history.data?.sources.length ? history.data : null;
  const trends = useApi("/api/trends/daily", params);
  const correlation = useApi("/api/correlation", { ...params, pollutant: "pm25" });
  const comparisons = useApi("/api/comparison/locations", params);
  const hotspots = useApi("/api/hotspots", params);
  const traffic = useApi("/api/traffic", params);
  const { dark } = useTheme();
  const tokens = useChartTokens();
  const s = summary.data || {};
  const independentData = independent.data || {};
  const trafficStats = independentData.traffic || {};
  const pollutionStats = stationData?.pollution || independentData.pollution || {};
  const pmDetail = field => stationData
    ? `${pollutionStats[field+"_observations"]} of ${stationData.daily.length} days · ${stationData.sources.join(" + ")}`
    : `${fmt(pollutionStats[field+"_observations"], 0)} independent records · ${independentData.pollution_source || "source unavailable"}`;
  const actualLocations = comparisons.data || [];
  const dataRows = traffic.data || [];
  const sourceNotice = filters.mode === "demonstration"
    ? "Demonstration results combine unverified public traffic with synthetic pollution values."
    : "Independent station readings cannot establish a traffic association. Correlations and hotspots require verified traffic and pollution measured at compatible places and times.";
  return <div className="page-content">
    <DataModeNotice mode={filters.mode} observations={s.matched_observations}/>
    <div className="overview-top">
      <section className="overview-intro">
        <p className="eyebrow">ENVIRONMENTAL DATA EXPLORER · BENGALURU</p>
        <h1>Bengaluru Traffic &amp; <span>Pollution Analytics</span></h1>
        <p className="intro-copy">Explore the relationship between vehicular traffic and particulate air pollution across Bengaluru.</p>
        <CityLink/>
        <div className="filter-coverage">
          <FilterToolbar filters={filters} setFilters={setFilters} locations={locations}/>
          <StationStatus filters={filters} setFilters={setFilters} history={history}/>
          <div className="coverage-grid">
            <div><span>PM record coverage</span><strong>{pollutionStats.coverage_start ? `${dateLabel(pollutionStats.coverage_start)} – ${dateLabel(pollutionStats.coverage_end)}` : "Unavailable for these filters"}</strong></div>
            <div><span>Study locations</span><strong>{fmt(locations.length, 0)}</strong></div>
          </div>
        </div>
        <div className="primary-metrics">
          {trafficStats.observations>0 && <Metric primary label="Mean dated traffic volume" value={fmt(trafficStats.mean_volume)} unit="source units"/>}
          <Metric primary label="Mean PM2.5" value={fmt(pollutionStats.mean_pm25)} unit="µg/m³"
            detail={pmDetail("pm25")}/>
          <Metric primary label="Mean PM10" value={fmt(pollutionStats.mean_pm10)} unit="µg/m³"
            detail={pmDetail("pm10")}/>
        </div>
      </section>
      <section className="overview-map">
        <div className="map-section-heading"><div><p className="eyebrow">GEOGRAPHICAL EXPLORATION</p><h2>Study locations</h2></div><span className="map-count">{locations.filter(item => item.latitude != null && item.longitude != null).length} mapped</span></div>
        <StateMessage loading={locations.length === 0 && summary.loading} error={comparisons.error} empty={!locations.length}>
          <StudyMap stations={stationData?.stations} locations={locations} comparison={actualLocations} hotspots={hotspots.data || []} filters={filters} setFilters={setFilters} tokens={tokens} dark={dark}/>
        </StateMessage>
      </section>
    </div>
    <RoadSurvey survey={independentData.survey} setFilters={setFilters}/>
    {!stationData && !history.loading && independentData.pollution_note && <div className="data-notice independent-note" role="status">{independentData.pollution_note}</div>}
    {!stationData && !history.loading && independentData.openaq_area_unassigned && <div className="data-notice independent-note" role="note">PM statistics use the discovered Bengaluru-area OpenAQ stations and are not attributed to the selected study locality.</div>}
    {stationData && <StationTrends data={stationData} tokens={tokens}/>}
    {filters.mode === "demonstration" && (!stationData || s.matched_observations > 0) ? <>
    <div className="secondary-metrics">
    <Metric label="Pearson · PM2.5" value={fmt(correlation.data?.pearson, 4)} detail={correlationInterpretation(correlation.data?.pearson)}/>
    <Metric label="Spearman · PM2.5" value={fmt(correlation.data?.spearman, 4)} detail={correlationInterpretation(correlation.data?.spearman)}/>
      <Metric label="Matched observations" value={fmt(s.matched_observations, 0)} detail="After current filters"/>
      <Metric label="Joint hotspot periods" value={fmt(s.hotspots, 0)} detail="Traffic + PM2.5"/>
    </div>
    <div className="analysis-grid">
      <Section title="Traffic and particulate trends" note="Matched observations only · independent source summaries are shown above">
        <TrendChart data={trends.data} tokens={tokens} compact/>
      </Section>
      <Section title="Traffic and PM2.5 association" note={`${fmt(correlation.data?.observations, 0)} matched observations`}>
        <ScatterPlot rows={dataRows} pollutant="pm25" tokens={tokens} height={215}/>
        <div className="correlation-results"><span>Pearson <strong>{fmt(correlation.data?.pearson, 4)}</strong></span><span>Spearman <strong>{fmt(correlation.data?.spearman, 4)}</strong></span><span>{correlationInterpretation(correlation.data?.pearson)}</span></div>
      </Section>
      <Section title="Key findings" note="Calculated from the current filters">
        <InsightList summary={s} correlation={correlation.data} locations={actualLocations} hotspots={hotspots.data || []} sourceNotice={sourceNotice}/>
      </Section>
    </div>
    </> : <Section title="Traffic and PM association"><p>{sourceNotice}</p></Section>}
    <p className="causation-note">Correlation indicates association and does not establish causation. Statistical significance should be interpreted cautiously for repeated time-series observations.</p>
  </div>;
}

function SummaryStatistics({ rows, field, unit }) {
  const values = rows.filter(row => row[field] != null).map(row => Number(row[field])).filter(Number.isFinite);
  const average = values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
  const minimum = values.length ? Math.min(...values) : null;
  const maximum = values.length ? Math.max(...values) : null;
  return <div className="summary-stat-row">
    <Metric label="Mean" value={fmt(average)} unit={unit}/>
    <Metric label="Minimum" value={fmt(minimum)} unit={unit}/>
    <Metric label="Maximum" value={fmt(maximum)} unit={unit}/>
    <Metric label="Records" value={fmt(values.length, 0)} detail="Available after filters"/>
  </div>;
}

function AirQualityPage({ filters, setFilters, locations }) {
  const history = useStationHistory(filters);
  const stationData = history.data?.sources.length ? history.data : null;
  const params = queryParams(filters);
  const pollution = useApi("/api/pollution", params);
  const daily = useApi("/api/trends/daily", params);
  const comparison = useApi("/api/comparison/locations", params);
  const tokens = useChartTokens();
  const rows = pollution.data || [];
  return <div className="page-content">
    <PageHeading title="Air quality" description="Explore particulate records for the selected dataset mode. Demonstration-mode values are synthetic; no current ambient conditions are represented."/>
    <FilterToolbar filters={filters} setFilters={setFilters} locations={locations}/>
    <StationStatus filters={filters} setFilters={setFilters} history={history}/>
    {stationData && <>
      <div className="report-grid">
        <SummaryStatistics rows={stationData.daily} field="pm25" unit="µg/m³"/>
        <SummaryStatistics rows={stationData.daily} field="pm10" unit="µg/m³"/>
      </div>
      <StationTrends data={stationData} tokens={tokens}/>
    </>}
    {!stationData && <DataModeNotice mode={filters.mode} observations={rows.length}/>}
    {(!stationData || rows.length > 0) && <StateMessage loading={pollution.loading || history.loading} error={pollution.error} empty={!rows.length}>
      {stationData && <h2>Stored study records</h2>}
      {!stationData && <div className="report-grid">
        <SummaryStatistics rows={rows} field="pm25" unit="µg/m³"/>
        <SummaryStatistics rows={rows} field="pm10" unit="µg/m³"/>
      </div>}
      <div className="report-grid">
        <Section title="Daily PM2.5 and PM10 trends" note="Both pollutants use µg/m³; missing values are not interpolated.">
          <div className="chart-area"><ResponsiveContainer width="100%" height="100%"><LineChart data={daily.data || []} margin={{ top: 8, right: 15, bottom: 4, left: 0 }}>
            <CartesianGrid stroke={tokens.grid} strokeDasharray="2 5" vertical={false}/><XAxis dataKey="date" tickFormatter={dateLabel} tick={{ fill: tokens.text, fontSize: 10 }} axisLine={{ stroke: tokens.grid }} tickLine={false}/>
            <YAxis tick={{ fill: tokens.text, fontSize: 10 }} axisLine={false} tickLine={false} label={{ value: "µg/m³", angle: -90, position: "insideLeft", fill: tokens.text, fontSize: 10 }}/>
            <Tooltip contentStyle={{ background: tokens.tooltip, borderColor: tokens.border, color: "var(--text)" }}/>
            <Legend/>
            <Line type="monotone" dataKey="pm25" name="PM2.5" stroke={tokens.pm25} strokeWidth={2} dot={false} activeDot={{ r: 4 }}/>
            <Line type="monotone" dataKey="pm10" name="PM10" stroke={tokens.pm10} strokeWidth={2} dot={false} activeDot={{ r: 4 }}/>
          </LineChart></ResponsiveContainer></div>
        </Section>
        <Section title="PM2.5 and PM10 by location" note="Mean concentration from the selected period and mode · µg/m³">
          <div className="chart-area"><ResponsiveContainer width="100%" height="100%"><BarChart data={comparison.data || []} margin={{ top: 8, right: 10, bottom: 28, left: 4 }}>
            <CartesianGrid stroke={tokens.grid} strokeDasharray="2 5" vertical={false}/><XAxis dataKey="location_name" angle={-25} textAnchor="end" interval={0} tick={{ fill: tokens.text, fontSize: 10 }} axisLine={{ stroke: tokens.grid }} tickLine={false}/>
            <YAxis tick={{ fill: tokens.text, fontSize: 10 }} axisLine={false} tickLine={false}/><Tooltip contentStyle={{ background: tokens.tooltip, borderColor: tokens.border, color: "var(--text)" }}/>
            <Legend/>
            <Bar dataKey="pm25" name="PM2.5 · µg/m³" fill={tokens.pm25} maxBarSize={34}/>
            <Bar dataKey="pm10" name="PM10 · µg/m³" fill={tokens.pm10} maxBarSize={34}/>
          </BarChart></ResponsiveContainer></div>
        </Section>
      </div>
      <Section title="Monitoring context" className="editorial-section">
        <p>PM2.5 refers to fine particles with aerodynamic diameters of 2.5 micrometres or smaller. PM10 includes particles with diameters of 10 micrometres or smaller. Health impacts depend on exposure and duration.</p>
        <p>This project does not convert concentrations to AQI or assign regulatory categories. Verify instrument, averaging interval, station and source metadata before interpreting measurements against standards.</p>
      </Section>
      <Section title="Monitoring location metadata" note="Stored coordinates and descriptions; not an assertion of current station activity">
        <DataTable rows={locations.filter(item => !filters.location || item.location_name === filters.location)}
          columns={[["location_name","Location"],["latitude","Latitude"],["longitude","Longitude"],["description","Stored description"]]}/>
      </Section>
    </StateMessage>}
  </div>;
}

function StationRanking({ data }) {
  const result = data?.pm25_comparison;
  if (!result) return null;
  const ranked = data.stations.filter(s => s.comparison_mean != null)
    .sort((a,b) => b.comparison_mean - a.comparison_mean)
    .map(s => ({ ...s, flag: s.pm25_hotspot ? "Hotspot" : "—" }));
  return <Section title="Relative PM2.5 hotspots" note="Bengaluru monitoring stations · independent of traffic">
    <div className="station-status">
      <p>{result.eligible} eligible stations · {result.dates.length} of {data.daily.length} dates shared.</p>
      {result.threshold == null
        ? <p>Insufficient comparable coverage to rank stations. Try a shorter period.</p>
        : <>
          <p><strong>{ranked.filter(s=>s.pm25_hotspot).length} flagged stations</strong> · 75th percentile {fmt(result.threshold,4)} µg/m³ · median {fmt(result.median,3)} µg/m³.</p>
          <DataTable rows={ranked} columns={[["name","Station"],["comparison_mean","Shared-day mean · µg/m³"],["flag","Relative flag"],["comparison_source","Source"]]}/>
          <details><summary>Dates used for comparison</summary><p>{result.dates.join(", ")}</p></details>
        </>}
      <p>Each station needs at least 18 hours per day on 75% of the dates. At least four stations must share half the selected dates. We compare means on those shared dates and flag values at or above the 75th percentile and above the median.</p>
      <p>These are EcoTraffic comparisons of preliminary CPCB readings via <a href="https://docs.openaq.org/resources/measurements">OpenAQ</a> and the <a href="https://airquality.xkdr.org/">India Air Quality Database, XKDR Forum</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>). They do not indicate official alerts, pollution causes or conditions between monitors.</p>
    </div>
  </Section>;
}

function HotspotsPage({ filters, setFilters, locations }) {
  const cityFilters = { ...filters, location: "" };
  const history = useStationHistory(cityFilters);
  const params = queryParams(filters);
  const comparison = useApi("/api/comparison/locations", params);
  const hotspots = useApi("/api/hotspots", params);
  const tokens = useChartTokens();
  const { dark } = useTheme();
  const rankedHotspots = [...(hotspots.data || [])].sort((a, b) => Number(b.intensity) - Number(a.intensity));
  return <div className="page-content">
    <PageHeading title="Hotspots and locations" description="PM2.5 rankings compare stations across Bengaluru for your dates. The locality filter applies to joint traffic and pollution results only."/>
    <FilterToolbar filters={filters} setFilters={setFilters} locations={locations}/>
    <StationStatus filters={cityFilters} setFilters={setFilters} history={history}/>
    {filters.mode === "demonstration" && <DataModeNotice mode={filters.mode}/>}
    <div className="hotspot-layout">
      <Section title="Bengaluru study locations" note="Markers use stored location coordinates; click a point to filter by location">
        <StudyMap stations={history.data?.stations} locations={locations} comparison={comparison.data || []} hotspots={hotspots.data || []} filters={filters} setFilters={setFilters} tokens={tokens} dark={dark}/>
      </Section>
      {history.data ? <StationRanking data={history.data}/> : <Section title="Matched location comparison" note="Selected filters · means">
        <DataTable rows={comparison.data || []} columns={[["location_name","Location"],["vehicle_count","Traffic volume · source units"],["pm25","PM2.5"],["pm10","PM10"],["observations","N"]]}/>
      </Section>}
    </div>
    {filters.mode === "demonstration"
      ? <Section title="Joint traffic and PM2.5 hotspot periods" note={`${(hotspots.data || []).length.toLocaleString()} demonstration matched records at or above both 75th-percentile thresholds`}>
        <DataTable rows={rankedHotspots.slice(0, 50)} columns={[["location_name","Location"],["timestamp","Date"],["vehicle_count","Traffic volume · source units"],["pm25","PM2.5 · µg/m³"],["intensity","Relative intensity"]]}/>
      </Section>
      : <p><NavLink to="/correlation">Explore jointly high days in the local CSV study</NavLink></p>}
    <p className="method-note">Joint hotspot calculations require traffic and pollution measurements matched by place and time. Independent station rankings cannot establish a traffic association.</p>
  </div>;
}

function DataTable({ rows = [], columns = [] }) {
  if (!rows.length) return <div className="table-empty">No records available for the selected filters.</div>;
  return <div className="table-scroll"><table className="data-table"><thead><tr>{columns.map(([key, title]) => <th key={key}>{title}</th>)}</tr></thead>
    <tbody>{rows.map((row, index) => <tr key={`${row.record_id || row.import_id || row.timestamp || row.location_name || index}-${index}`}>
      {columns.map(([key]) => <td key={key}>{key === "timestamp" ? dateLabel(row[key]) : typeof row[key] === "number" ? fmt(row[key], key === "observations" ? 0 : 2) : row[key] ?? "—"}</td>)}
    </tr>)}</tbody>
  </table></div>;
}

function DatasetsPage({ filters, setFilters, locations }) {
  const imports = useApi("/api/datasets");
  const quality = useApi("/api/data-quality");
  const traffic = useApi("/api/traffic", queryParams(filters));
  const pollution = useApi("/api/pollution", queryParams(filters));
  const [providerRefresh, setProviderRefresh] = useState(0);
  const providers = useApi("/api/providers/status", { refresh: providerRefresh });
  const stationState = useApi("/api/providers/openaq/stations", { refresh: providerRefresh });
  const measurementState = useApi("/api/providers/openaq/measurements", {
    refresh: providerRefresh,
    limit: 25
  });
  const coverageState = useApi("/api/providers/coverage", { refresh: providerRefresh });
  const survey = useApi("/api/traffic/survey", {
    location: filters.location || undefined
  });
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [providerMessage, setProviderMessage] = useState("");
  const [providerBusy, setProviderBusy] = useState(false);
  const [providerProgress, setProviderProgress] = useState("");
  const stationRows = (stationState.data || []).flatMap(station =>
    station.sensors.map(sensor => ({
      ...sensor,
      station_name: station.name,
      provider_name: station.provider_name,
      source_url: station.source_url,
      license_metadata_json: station.license_metadata_json
    }))
  );
  const rangeDays = filters.start && filters.end
    ? Math.floor((Date.parse(`${filters.end}T00:00:00Z`) - Date.parse(`${filters.start}T00:00:00Z`)) / 86400000) + 1
    : 0;
  const validSyncRange = rangeDays > 0 && rangeDays <= 366;
  async function providerAction(path, body = {}) {
    setProviderBusy(true); setProviderMessage("");
    try {
      const response = await api.post(path, body);
      setProviderMessage(response.data.note || response.data.analysis_note ||
        `${response.data.status}: ${fmt(response.data.records_inserted ?? response.data.sensors, 0)} records saved.`);
      setProviderRefresh(value => value + 1);
    } catch (error) {
      setProviderMessage(error?.response?.data?.detail || error.message);
    } finally { setProviderBusy(false); }
  }
  async function syncData() {
    const openaq = providers.data?.openaq;
    if (!openaq?.configured) {
      setProviderMessage("OpenAQ API key is not configured in the project-root .env; no provider request was made.");
      return;
    }
    if (!openaq.requests_enabled) {
      setProviderMessage("Provider requests are disabled. Configure rotated credentials in the project-root .env, then explicitly enable provider requests.");
      return;
    }
    if ((filters.start || filters.end) && !validSyncRange) {
      setProviderMessage("Choose both dates and a valid range of 1–366 days, or clear both dates to sync latest observations only.");
      return;
    }
    setProviderBusy(true);
    setProviderMessage("");
    let received = 0;
    let inserted = 0;
    try {
      setProviderProgress("Authenticating with OpenAQ…");
      await api.post("/api/providers/openaq/test");
      setProviderProgress("Discovering Bengaluru monitoring stations…");
      const discovery = await api.post("/api/providers/openaq/discover");
      setProviderProgress("Fetching latest provider observations…");
      const latest = await api.post("/api/providers/openaq/latest");
      received += latest.data.records_received || 0;
      inserted += latest.data.records_inserted || 0;
      if (validSyncRange) {
        setProviderProgress("Importing hourly observations for the selected dates…");
        const history = await api.post("/api/providers/openaq/sync", {
          start: filters.start,
          end: filters.end
        });
        received += history.data.records_received || 0;
        inserted += history.data.records_inserted || 0;
      }
      const trafficNote = "Local road files are read separately.";
      setProviderMessage(
        `Sync complete: ${fmt(received, 0)} observations received, ${fmt(inserted, 0)} newly stored; ` +
        `${fmt(discovery.data.stations, 0)} stations discovered; ` +
        `${validSyncRange ? "selected hourly history requested" : "history skipped (no date range selected)"}; ${trafficNote}.`
      );
    } catch (error) {
      setProviderMessage(
        `${error?.response?.data?.detail || error.message} ` +
        `Sync stopped; ${fmt(inserted, 0)} new observations stored before the error.`
      );
    } finally {
      setProviderProgress("");
      setProviderBusy(false);
      setProviderRefresh(value => value + 1);
    }
  }
  async function upload(kind, event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setBusy(true); setMessage("");
    try {
      const body = new FormData(); body.append("file", file);
      const response = await api.post(`/api/upload/${kind}`, body, { headers: { "Content-Type": "multipart/form-data" } });
      const quality = response.data.quality;
      setMessage(`${response.data.status}: ${fmt(quality.accepted_records ?? quality.valid_records, 0)} accepted; ${fmt(quality.invalid_records, 0)} invalid; ${fmt(quality.duplicate_records, 0)} duplicate; ${fmt(quality.excluded_records, 0)} intentionally excluded.`);
      window.location.reload();
    } catch (error) {
      setMessage(error?.response?.data?.detail || error.message);
    } finally { setBusy(false); event.target.value = ""; }
  }
  const q = quality.data || {};
  return <div className="page-content">
    <Section title="Local traffic sources"><p>Banglore_traffic_Dataset.csv · 8,936 dated road records. Identical to the existing public file and counted once. bangalore_routes.csv · 2,100,000 undated route rows. Both remain unverified and separate from database totals.</p><CityLink/></Section>
    <PageHeading title="Dataset management" description="Upload, validate and review source files while keeping real and demonstration records distinguishable."
      actions={<button className="outline-button" disabled title="Matching is paused until geographic, date, and completeness validation is implemented">Alignment pending</button>}/>
    <FilterToolbar filters={filters} setFilters={setFilters} locations={locations}/>
    <RoadSurvey survey={survey.data} setFilters={setFilters}/>
    <DataModeNotice mode={filters.mode}/>
    <p className="method-note">Record matching is paused until geographic, date, and completeness validation is implemented. Existing demonstration observations are preserved.</p>
    {message && <div className="form-message" role="status">{message}</div>}
    <div className="dataset-summary">
      <Metric label="Traffic records" value={fmt(q.traffic_records, 0)}/>
      <Metric label="Pollution records" value={fmt(q.pollution_records, 0)}/>
      <Metric label="Matched records" value={fmt(q.matched_records, 0)}/>
      <Metric label="Unmatched traffic records" value={fmt(q.unmatched_records, 0)}/>
    </div>
    <Section title="External data providers" note="Provider records are persisted separately and are not silently mixed with the existing traffic or demonstration datasets.">
      <div className="report-grid">
        <div>
          <h3>OpenAQ · measured particulate observations</h3>
          <p>Credential: {providers.data?.openaq?.configured ? "configured" : "not configured"} · API requests: {providers.data?.openaq?.requests_enabled ? "enabled" : "paused"}</p>
          <p>{fmt(providers.data?.counts?.openaq_stations, 0)} stations · {fmt(providers.data?.counts?.openaq_sensors, 0)} PM2.5/PM10 sensors · {fmt(providers.data?.counts?.openaq_observations, 0)} stored observations</p>
          <div className="heading-actions">
            <button className="solid-button" disabled={providerBusy} onClick={syncData}>{providerBusy ? "Syncing…" : "Sync Data"}</button>
            <button className="outline-button" disabled={providerBusy || !providers.data?.openaq?.ready} onClick={() => providerAction("/api/providers/openaq/test")}>Test OpenAQ</button>
            <button className="outline-button" disabled={providerBusy || !providers.data?.openaq?.ready} onClick={() => providerAction("/api/providers/openaq/discover")}>Discover Bengaluru stations</button>
            <button className="outline-button" disabled={providerBusy || !providers.data?.openaq?.ready || !stationRows.length} onClick={() => providerAction("/api/providers/openaq/latest")}>Fetch latest readings</button>
            <button className="solid-button" disabled={providerBusy || !providers.data?.openaq?.ready || !stationRows.length || !validSyncRange}
              onClick={() => providerAction("/api/providers/openaq/sync", { start: filters.start, end: filters.end })}>Import selected hourly dates</button>
          </div>
          <p className="method-note">Use a date range of 1–366 days. Hourly readings retain provider timestamps, units and station/sensor IDs. Review the upstream data provider's licence terms and attribution requirements.</p>
          <p className="method-note">Last successful provider sync: {(providers.data?.recent_syncs || []).find(item => item.status === "completed")?.completed_at_utc || "none recorded"}.</p>
        </div>
      </div>
      {providerProgress && <div className="form-message" role="status" aria-live="polite">{providerProgress}</div>}
      {providerMessage && <div className="form-message" role="status" aria-live="polite">{providerMessage}</div>}
      {!providers.data?.openaq?.requests_enabled && <p className="method-note">Provider requests are deliberately paused. After rotating any previously exposed credential, set OPENAQ_API_KEY in the project-root .env and enable PROVIDER_API_REQUESTS_ENABLED=true.</p>}
      <p className="method-note">{providers.data?.analysis_matching?.reason}</p>
    </Section>
    <Section title="Verified location coverage" note="Counts include only location-specific verified measurements. Citywide OpenAQ stations remain unassigned until a reviewed geographic mapping exists.">
      <DataTable rows={coverageState.data?.locations || []} columns={[
        ["location_name","Study location"],["mapped_openaq_stations","Mapped OpenAQ stations"],
        ["traffic_records","Verified traffic records"],
        ["traffic_coverage_start","Traffic from"],["traffic_coverage_end","Traffic to"],
        ["latest_traffic_observation","Latest traffic timestamp"],
        ["pm25_records","Verified PM2.5 records"],["pm10_records","Verified PM10 records"],
        ["pollution_coverage_start","PM from"],["pollution_coverage_end","PM to"],
        ["latest_pm_observation","Latest PM timestamp"],["matched_observations","Verified matched"],
        ["mapping_status","Geographic coverage status"]
      ]}/>
      <p className="method-note">{coverageState.data?.note}</p>
      <p className="method-note">Unassigned OpenAQ inventory: {fmt(coverageState.data?.bengaluru_area_openaq_unassigned?.stations, 0)} stations; PM2.5 {fmt(coverageState.data?.bengaluru_area_openaq_unassigned?.pm25_observations, 0)} and PM10 {fmt(coverageState.data?.bengaluru_area_openaq_unassigned?.pm10_observations, 0)} hourly observations; coverage {coverageState.data?.bengaluru_area_openaq_unassigned?.coverage_start || "—"} to {coverageState.data?.bengaluru_area_openaq_unassigned?.coverage_end || "—"}; latest {coverageState.data?.bengaluru_area_openaq_unassigned?.latest_observation || "—"}.</p>
    </Section>
    <Section title="OpenAQ station and sensor inventory" note="Coverage dates come from OpenAQ sensor metadata; they do not imply continuous observations.">
      <DataTable rows={stationRows} columns={[
        ["station_name","Station"],["provider_name","Data provider"],["provider_location_id","Location ID"],
        ["provider_sensor_id","Sensor ID"],["parameter_name","Pollutant"],["unit","Unit"],
        ["source_url","Source URL"],["license_metadata_json","Licence metadata"],
        ["first_available_utc","First available (UTC)"],["last_available_utc","Latest coverage date (UTC)"],
        ["reported_percent_coverage","Provider coverage %"],["reported_percent_complete","Provider completeness %"],
        ["latest_value","Latest sensor value"],["latest_at_utc","Latest observation timestamp (UTC)"]
      ]}/>
      <p className="method-note">OpenAQ coverage/completeness percentages are provider metadata, not proof of continuous daily coverage.</p>
    </Section>
    <Section title="Latest OpenAQ observations" note="Provider observation times are shown separately from retrieval times; these records are not matched to traffic.">
      <DataTable rows={measurementState.data || []} columns={[
        ["station_name","Station"],["parameter","Pollutant"],["value","Value"],["unit","Unit"],
        ["observed_from_utc","Observed (UTC)"],["record_kind","Record kind"]
      ]}/>
    </Section>
    <div className="upload-grid">
      <label className="upload-zone"><Upload size={19}/><strong>Upload traffic CSV</strong><span>CSV with date, location and traffic volume</span><input type="file" accept=".csv,text/csv" onChange={event => upload("traffic", event)}/></label>
      <label className="upload-zone"><Upload size={19}/><strong>Upload pollution CSV</strong><span>CSV with timestamp and PM2.5/PM10 columns</span><input type="file" accept=".csv,text/csv" onChange={event => upload("pollution", event)}/></label>
    </div>
    <div className="report-grid">
      <Section title="Matched traffic preview" note={`Matched records only; up to 12 of ${traffic.data?.length || 0}. This is not the raw traffic dataset.`}>
        <DataTable rows={(traffic.data || []).slice(0, 12)} columns={[["timestamp","Date"],["location_name","Area"],["road_intersection_name","Road/intersection"],["vehicle_count","Traffic volume · source units"]]}/>
      </Section>
      <Section title="Matched pollution preview" note={`Matched records only; up to 12 of ${pollution.data?.length || 0}. This is not the raw pollution dataset.`}>
        <DataTable rows={(pollution.data || []).slice(0, 12)} columns={[["timestamp","Date"],["location_name","Location"],["pm25","PM2.5 · µg/m³"],["pm10","PM10 · µg/m³"]]}/>
      </Section>
    </div>
    <Section title="Import history" note="Source attribution and data classification from the backend import records">
      <DataTable rows={imports.data || []} columns={[["filename","File"],["dataset_type","Type"],["source","Source"],["total_records","Original"],["valid_records","Accepted"],["invalid_records","Invalid"],["duplicate_records","Duplicate"],["excluded_records","Excluded"],["data_type","Classification"],["imported_at","Imported"]]}/>
    </Section>
  </div>;
}

function ReportsPage({ filters, setFilters, locations }) {
  const params = queryParams(filters);
  const independent = useApi("/api/dashboard/independent", params);
  const history = useStationHistory(filters);
  const summary = independent.data || {};
  const traffic = summary.traffic || {};
  const pollution = history.data?.sources.length
    ? history.data.pollution
    : summary.pollution || {};
  const dateRange = `${filters.start || "all available dates"} ? ${filters.end || "latest available date"}`;
  const exportParams = new URLSearchParams(Object.fromEntries(
    Object.entries(params).filter(([, value]) => value)
  ));
  return <div className="page-content report-page">
    <PageHeading title="Research report" description="Filter-specific summary of available traffic-volume and particulate observations."
      actions={<>{filters.mode === "demonstration" && <a className="solid-button link-button" href={`${API_BASE}/api/export/csv?${exportParams}`}><ArrowDownToLine size={15}/>Export demonstration CSV</a>}<button className="outline-button" onClick={() => window.print()}>Print report</button></>}/>
    <FilterToolbar filters={filters} setFilters={setFilters} locations={locations}/>
    <article className="report-document">
      <div className="report-kicker">ECOTRAFFIC ? STUDY SUMMARY</div><h2>Traffic and particulate observations in Bengaluru</h2>
      <p className="report-meta">Period: {dateRange} <span>Location: {filters.location || "All study locations"}</span></p>
      <div className="report-stat-grid">
        <Metric label="Mean traffic volume" value={fmt(traffic.mean_volume)} unit="source units" detail={`${fmt(traffic.observations, 0)} observations`}/>
        <Metric label="Mean PM2.5" value={fmt(pollution.mean_pm25)} unit="?g/m?" detail={`${fmt(pollution.pm25_observations, 0)} observations`}/>
        <Metric label="Mean PM10" value={fmt(pollution.mean_pm10)} unit="?g/m?" detail={`${fmt(pollution.pm10_observations, 0)} observations`}/>
      </div>
      <p>Traffic coverage: {traffic.coverage_start || "N/A"} ? {traffic.coverage_end || "N/A"}.</p>
      <p>PM coverage: {pollution.coverage_start || "N/A"} ? {pollution.coverage_end || "N/A"} ? pollutant measurements remain station-specific.</p>
      {summary.traffic_note && <p>{summary.traffic_note}</p>}
      {summary.pollution_note && <p>{summary.pollution_note}</p>}
      <p>Correlation does not establish causation. Ordinary p-values may not account for dependence among repeated time-series observations.</p>
      <h3>Sources and limitations</h3>
      <p>Traffic values are volumes in source units, not speeds or provider-generated congestion estimates. Pollution averages are shown only when compatible station observations are available. No unsupported correlation or citywide-to-locality assignment is inferred.</p>
    </article>
  </div>;
}

function AboutPage() {
  return <div className="page-content editorial-page">
    <p className="eyebrow">ENVIRONMENTAL STUDIES · RESEARCH PROJECT</p>
    <h1>Understanding the relationship between <span>traffic and air quality.</span></h1>
    <p className="editorial-lead">EcoTraffic is a software-based research and visualization project exploring how vehicular traffic measurements may be associated with particulate air pollution in Bengaluru.</p>
    <div className="editorial-columns">
      <article><h2>Problem statement</h2><p>Urban transportation contributes to emissions and resuspended particles, while ambient PM2.5 and PM10 are influenced by many other sources and weather conditions. Matching traffic and monitoring observations in space and time is essential for responsible analysis.</p></article>
      <article><h2>Research objectives</h2><ul><li>Clean and validate user-supplied or documented datasets.</li><li>Align traffic and pollution observations without inventing compatible records.</li><li>Compare linear and monotonic associations with Pearson and Spearman methods.</li><li>Explore daily patterns and percentile-based relative hotspots.</li></ul></article>
      <article><h2>Methodology</h2><p>Records are standardized, validated and matched through the current backend workflow. Pearson estimates linear association; Spearman estimates rank-based monotonic association. Hotspots use the existing percentile thresholds.</p><p>Associations are descriptive, not causal. Repeated time-series observations may violate the independence assumption behind ordinary p-values.</p></article>
      <article><h2>Data sources and limitations</h2><p>Traffic source candidate: Bengaluru traffic sample published on Kaggle and mirrored on GitHub. Pollution source candidates include CPCB/KSPCB station observations, OpenCity and OpenAQ. Access, location compatibility and temporal overlap must be verified for each dataset.</p><p>Demonstration values are synthetic where labelled; they are not observed pollution results. No live AQI, current station readings or emissions estimates are inferred.</p></article>
    </div>
    <div className="about-footer">
      <section><h2>Environmental significance</h2><p>Evidence-based mobility planning can support healthier urban environments when it uses representative measurements, validated methods and transparent uncertainty.</p></section>
      <section><h2>Sustainable Development Goals</h2><p><strong>SDG 11 · Sustainable Cities and Communities</strong><br/>Target 11.6: reduce the adverse per-capita environmental impact of cities.</p><p><strong>SDG 3 · Good Health and Well-being</strong><br/>Target 3.9: reduce illnesses and deaths from hazardous chemicals and air, water and soil pollution.</p></section>
      <section><h2>Technology</h2><p>React, Vite, FastAPI, SQLite/MySQL-compatible schema, Pandas, SciPy, Recharts and OpenStreetMap.</p></section>
    </div>
    <p className="references">References: <a href="https://airquality.cpcb.gov.in/ccr/" target="_blank" rel="noreferrer">CPCB air quality portal</a> · <a href="https://explore.openaq.org/" target="_blank" rel="noreferrer">OpenAQ Explorer</a> · <a href="https://data.opencity.in/" target="_blank" rel="noreferrer">OpenCity</a> · <a href="https://sdgs.un.org/goals/goal11" target="_blank" rel="noreferrer">UN SDG 11</a> · <a href="https://sdgs.un.org/goals/goal3" target="_blank" rel="noreferrer">UN SDG 3</a></p>
  </div>;
}

const exampleStudy = {location:"Hebbal",road:"",start:"2023-10-25",end:"2023-12-25",metric:"volume",pm:"pm25"};
const StudyContext = createContext(null);
const trafficLabels = {volume:"Traffic volume", speed:"Average speed", congestion:"Congestion level", index:"Travel time index"};
function RoutePatterns() {
  const {data,loading,error} = useApi("/api/local/routes");
  const [selection,set] = useState({});
  const keys = ["vehicles","speed","distance","travel_time","signal_time","road_capacity"];
  const groups = new Map();
  for (const r of data || []) {
    if (!Object.entries(selection).every(([k,v])=>!v || String(r[k])===v)) continue;
    const g = groups.get(r.hour) || {hour:r.hour,n:0};
    g.n += r.n;
    keys.forEach(k=>g[k]=(g[k]||0)+r[k]);
    groups.set(r.hour,g);
  }
  const rows = [...groups.values()].sort((a,b)=>a.hour-b.hour);
  rows.forEach(r=>keys.forEach(k=>r[k]/=r.n));
  return <Section title="Hourly route patterns" note="bangalore_routes.csv · all endpoints · undated and unverified. These filters are independent of the dated study. Means use source units.">
    {loading ? <p>Summarising 2.1 million route rows…</p> : error ? <p role="alert">{String(error)}</p> : <>
      <div className="filter-toolbar">{["day_of_week","weather","is_peak"].map((k,i)=><label className="filter-field" key={k}>{["Weekday","Weather","Peak flag"][i]}
        <select onChange={e=>set({...selection,[k]:e.target.value})}><option value="">All</option>
          {[...new Set(data.map(r=>r[k]))].map(v=><option key={v} value={v}>{k==="is_peak"?(v?"Peak":"Off peak"):v}</option>)}
        </select></label>)}</div>
      <p>{fmt(rows.reduce((n,r)=>n+r.n,0))} route rows · each row has equal weight.</p>
      <div className="station-status"><DataTable rows={rows} columns={[["hour","Hour"],["n","Rows"],...keys.map(k=>[k,"Mean "+k.replace("_"," ")])]}/></div>
    </>}
  </Section>;
}

function StudyHeading({page}) {
  const description = "Exploratory comparison · traffic volume, speed and congestion come from an unverified CSV. Units and counting intervals are undocumented. Pollution comes from monitoring stations.";
  if (page !== "Home") return <PageHeading title={page+" · local road study"} description={description}/>;
  return <header className="home-scene">
    <div className="home-scene-art" aria-hidden="true">
      <img src={bengaluruDawn} width="2172" height="724" alt="" />
      <i/><i/><i/>
    </div>
    <div className="home-scene-copy">
      <p className="eyebrow"><Sun size={17} aria-hidden="true"/> EcoTraffic · Local road study</p>
      <h1>Bengaluru <span>traffic and pollution</span></h1>
      <p className="page-description">{description}</p>
    </div>
  </header>;
}

function LocalStudy({page, locations=[]}) {
  const [q,set] = useContext(StudyContext);
  const [result,save] = useState({});
  const tokens = useChartTokens();
  const {dark} = useTheme();
  const change = (k,v)=>set(prev=>({...prev,[k]:v,...(k==="location"?{road:""}:{})}));
  const compare = page !== "Traffic";
  useEffect(()=>{
    const controller = new AbortController();
    const {location,road,start,end,metric,pm}=q;
    const timer=setTimeout(async()=>{
      try {
        if(!start || !end || start>end) throw Error("Choose both dates in order.");
        const {data}=await api.post("/api/local/study",{location,start,end},{params:{road,metric,pm,compare},signal:controller.signal});
        if(!controller.signal.aborted) save({q,compare,data});
      } catch(e) {
        if(!controller.signal.aborted) save(last=>({...last,q,compare,error:typeof e.response?.data?.detail==="string"?e.response.data.detail:e.message}));
      }
    },400);
    return ()=>{clearTimeout(timer);controller.abort()};
  },[q,compare]);
  const current=result.q===q && result.compare===compare;
  const data=current && !result.error ? result.data : null;
  const rows=data?.rows||[], pairs=rows.filter(r=>r.pm!=null), stats=data?.stats;
  const avg=(list,k)=>fmt(list.reduce((n,r)=>n+r[k],0)/list.length);
  const label=trafficLabels[q.metric], pm=q.pm==="pm25"?"PM2.5":"PM10";
  const field=(title,k,options)=><label className="filter-field">{title}<select value={q[k]} onChange={e=>change(k,e.target.value)}>{options.map(([v,t])=><option key={v} value={v}>{t}</option>)}</select></label>;
  const site=data?.stations?.[0];
  return <div className="page-content">
    <StudyHeading page={page}/>
    <div className="filter-toolbar">
      {field("Area","location",(result.data?.areas||[q.location]).map(a=>[a,a]))}
      {field("Road","road",[["","All roads"],...(result.q?.location===q.location?result.data?.roads||[]:q.road?[q.road]:[]).map(a=>[a,a])])}
      {["start","end"].map((k,i)=><label key={k} className="filter-field">{i?"To":"From"}<input type="date" value={q[k]} onChange={e=>change(k,e.target.value)}/></label>)}
      {field("Traffic measure","metric",Object.entries(trafficLabels))}
      {compare && field("Pollutant","pm",[["pm25","PM2.5"],["pm10","PM10"]])}
      <button className="text-button" onClick={()=>set({...exampleStudy})}>Hebbal example</button>
    </div>
    <p>Traffic history · {data?.first ? dateLabel(data.first)+" – "+dateLabel(data.last)+" for this selection" : "1 Jan 2022 – 9 Aug 2024 across eight areas"} · gaps possible · up to 366 days per request.</p>
    {!current ? <p role="status">Loading study…</p> : result.error ? <p role="alert">{result.error}</p> : !rows.length ? <p>No dated rows. Try the Hebbal example.</p> : <>
      <p><strong>{q.location} · {q.road||"All roads"}</strong> · {q.start} – {q.end} · {data.records} road records on {rows.length} dates.</p>
      <div className="secondary-metrics">{Object.entries(trafficLabels).map(([k,t])=><Metric key={k} label={t} value={avg(rows,k)} detail="Mean across traffic days"/>)}</div>
      {data.warnings?.map(w=><p key={w} role="status">{w}</p>)}
      {site && <p>{site.name} · {fmt(site.distance_km)} km from the area study point · {site.source}. Distance to individual roads is unknown.</p>}
      {compare && !pairs.length && <p>No usable same-day station pairs. Choose another locality, pollutant or period.</p>}
      {pairs.length>0 && <>
        <h2>{pairs.length} paired days · {label} and {pm}</h2>
        <div className="secondary-metrics">
          <Metric label={label} value={avg(pairs,q.metric)} detail="Paired-day mean"/>
          <Metric label={pm} value={avg(pairs,"pm")} unit="µg/m³" detail="Paired-day mean"/>
          {stats.pearson!=null && <><Metric label="Pearson r" value={fmt(stats.pearson,3)} detail="Linear association"/><Metric label="Spearman ρ" value={fmt(stats.spearman,3)} detail="Rank association"/></>}
        </div>
        {stats.pearson==null && <p>Correlation needs seven pairs and variation in both measures.</p>}
        {stats.pearson!=null && q.metric==="volume" && <p>{pairs.filter(r=>r.high).length} jointly high days · both values at or above their paired 75th percentiles. See daily evidence below.</p>}
      </>}
      {page!=="Home" && <Section title={pairs.length ? label+" and "+pm : label+" by date"} note="Each point represents one date. Traffic uses original source units.">
        <ResponsiveContainer width="100%" height={280}>
          {pairs.length && page==="Compare" ? <LineChart data={pairs.map(r=>({...r,time:Date.parse(r.date)}))}>
            <CartesianGrid stroke={tokens.grid}/>
            <XAxis type="number" dataKey="time" domain={["dataMin","dataMax"]} tickFormatter={v=>new Date(v).toISOString().slice(5,10)}/>
            <YAxis yAxisId="traffic" width={70}/><YAxis yAxisId="pm" orientation="right"/>
            <Tooltip labelFormatter={t=>new Date(t).toISOString().slice(0,10)} formatter={v=>fmt(v)}/><Legend/>
            <Line yAxisId="traffic" dataKey={q.metric} name={label+" · left axis"} stroke={tokens.traffic} strokeWidth={0} dot={{fill:tokens.traffic,r:3}}/>
            <Line yAxisId="pm" dataKey="pm" name={pm+" · µg/m³ · right axis"} stroke={tokens.pm25} strokeWidth={0} dot={{fill:tokens.pm25,r:3}}/>
          </LineChart> : pairs.length ? <ScatterChart margin={{bottom:25,left:20,right:20,top:10}}>
            <CartesianGrid stroke={tokens.grid}/><XAxis type="number" dataKey={q.metric} name={label} label={{value:label,position:"bottom"}}/>
            <YAxis type="number" dataKey="pm" name={pm} label={{value:pm+" (µg/m³)",angle:-90,position:"insideLeft"}}/>
            <Tooltip content={({active,payload})=>{const r=payload?.[0]?.payload;return active&&r?<div style={{background:tokens.tooltip,padding:12}}>{r.date} · {fmt(r[q.metric])} · {fmt(r.pm)} µg/m³</div>:null}}/>
            <Scatter data={pairs} fill={tokens.pm25} isAnimationActive={false}/>
          </ScatterChart> : <LineChart data={rows}><CartesianGrid stroke={tokens.grid}/><XAxis dataKey="date" minTickGap={40}/><YAxis width={72}/><Tooltip/><Line name={label} dataKey={q.metric} stroke={tokens.traffic} strokeWidth={0} dot={{r:3,fill:tokens.traffic}}/></LineChart>}
        </ResponsiveContainer>
      </Section>}
      <div className="station-status"><p>Banglore_traffic_Dataset.csv · each day averages the available roads, then each day receives equal weight. Road coverage may change. Pairs use the same local date and nearest eligible CPCB station within 10 km via <a href="https://openaq.org">OpenAQ</a> or <a href="https://airquality.xkdr.org/">XKDR Forum (CC BY 4.0)</a>, with at least 18 hours of PM coverage. These exploratory associations cannot verify vehicle counts or establish causation.</p>
      <details><summary>Daily evidence and contributing roads</summary><DataTable rows={rows.map(r=>({...r,status:r.high?"Jointly high":r.pm==null?"Unpaired":"Paired"}))} columns={[["date","Date"],["roads","Roads"],[q.metric,label],...(pairs.length?[["pm",pm+" · µg/m³"],["source","PM source"],["status","Result"]]:[])]}/></details></div>
      {page==="Home" && <Section title="Study points and selected station"><StudyMap locations={locations.filter(l=>data.areas.includes(l.location_name))} stations={data.stations} filters={{...q,mode:"real"}} setFilters={fn=>change("location",fn(q).location||"Hebbal")} tokens={tokens} dark={dark}/></Section>}
    </>}
    {page==="Traffic" && <RoutePatterns/>}
    {page==="Reports" && <button className="solid-button" onClick={()=>window.print()}>Print study</button>}
    <p><NavLink to="/traffic">Hourly route patterns</NavLink> · <NavLink to="/compare">Compare local readings</NavLink> · <NavLink to="/city">Citywide congestion archive</NavLink> · <NavLink to="/stations">Station dashboard and August road survey</NavLink></p>
  </div>;
}

function App() {
  const study = useState(exampleStudy);
  const [menuOpen, setMenuOpen] = useState(false);
  const [filters, setFilters] = useState({...DEFAULT_FILTERS,...exampleStudy});
  useEffect(()=>{
    const {location,start,end}=study[0];
    setFilters(prev=>({...prev,location,start,end,mode:"real"}));
  },[study[0].location,study[0].start,study[0].end]);
  const locationsState = useApi("/api/locations", { mode: filters.mode });
  const locations = locationsState.data || [];
  return <BrowserRouter><PageShell menuOpen={menuOpen} setMenuOpen={setMenuOpen}>
    <StudyContext.Provider value={study}><Routes>
      <Route path="/city" element={<CityComparison/>}/>
      <Route path="/stations" element={<Overview filters={filters} setFilters={setFilters} locations={locations}/>}/>
      {Object.entries({"/":"Home","/traffic":"Traffic","/compare":"Compare","/correlation":"Correlation","/reports":"Reports"}).map(([path,page])=><Route key={path} path={path} element={<LocalStudy page={page} locations={locations}/>}/>)}
      <Route path="/pollution" element={<AirQualityPage filters={filters} setFilters={setFilters} locations={locations}/>}/>
      <Route path="/hotspots" element={<HotspotsPage filters={filters} setFilters={setFilters} locations={locations}/>}/>
      <Route path="/datasets" element={<DatasetsPage filters={filters} setFilters={setFilters} locations={locations}/>}/>
      <Route path="/stored-report" element={<ReportsPage filters={filters} setFilters={setFilters} locations={locations}/>}/>
      <Route path="/about" element={<AboutPage/>}/>
    </Routes></StudyContext.Provider>
  </PageShell></BrowserRouter>;
}

ReactDOM.createRoot(document.getElementById("root")).render(<ThemeProvider><App/></ThemeProvider>);
