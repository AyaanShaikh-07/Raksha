/* Raksha route map: Google-Maps-style road route to ONE verified real facility.
 * Served at /raksha/assets/route_map.js (shared by the caller screen and the responder dashboard).
 *
 * - Leaflet + OpenStreetMap tiles when available (no API key, no paid service).
 * - SVG fallback (same data) if Leaflet cannot load (offline / blocked CDN).
 * - Road geometry comes only from OSRM via the Raksha server. Nothing is synthesised:
 *   when OSRM fails, only a dashed line labelled "Straight-line distance" is drawn, with no travel time.
 * - Simulated demo stations are drawn as hollow dashed "SIM" markers and can never be a destination.
 */
(function (global) {
  "use strict";

  const ROUTE_BLUE = "#1a73e8";
  const ROUTE_CASING = "#ffffff";
  const ROUTE_OUTLINE = "#185abc";
  const DEST_RED = "#ea4335";
  const CATEGORY = {
    hospital: { label: "Hospital / Clinic", glyph: "H", shape: "square", fallback: "#d93025" },
    police: { label: "Police Station", glyph: "P", shape: "diamond", fallback: "#1967d2" },
    fire: { label: "Fire Station", glyph: "F", shape: "triangle", fallback: "#e8710a" },
  };
  const CSS_VAR = { hospital: "--med", police: "--police", fire: "--fire" };

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function catColor(cat) {
    const c = CATEGORY[cat];
    if (!c) return "#5f6368";
    try {
      const v = getComputedStyle(document.documentElement).getPropertyValue(CSS_VAR[cat]).trim();
      return v || c.fallback;
    } catch (e) {
      return c.fallback;
    }
  }
  function fmtMin(min) {
    if (min == null) return null;
    if (min < 1) return "<1 min";
    if (min < 60) return `${Math.round(min)} min`;
    const h = Math.floor(min / 60), m = Math.round(min % 60);
    return m ? `${h} hr ${m} min` : `${h} hr`;
  }
  function fmtKm(km) {
    if (km == null) return null;
    return km < 1 ? `${Math.round(km * 1000)} m` : `${Number(km).toFixed(1)} km`;
  }

  /* ---------------------------------------------------------------- summary panel */
  function summaryHtml(route, opts) {
    opts = opts || {};
    if (!route) {
      return opts.hasRealFacilities
        ? '<div class="route-sum muted">Select a verified real facility to show the road route.</div>'
        : '<div class="route-sum muted">Routing cannot currently be calculated: no verified real-world facility is available yet. Refresh nearby facilities (OpenStreetMap). Simulated demo stations are never used as destinations.</div>';
    }
    if (route.status === "unavailable") {
      return `<div class="route-sum route-unavail" role="status" data-route-status="unavailable">⚠️ ${esc(route.message || "Routing cannot currently be calculated.")}</div>`;
    }
    const d = route.destination || {};
    const col = catColor(d.category);
    const dest = `<div class="route-dest"><span class="route-dest-name">${esc(d.name)}</span>
      <span class="chip" style="border-color:${col};color:${col}">${esc(d.category_label || d.category)}</span>
      <span class="chip">Verified real facility · ${esc(d.data_source || "OpenStreetMap")}</span></div>`;
    if (route.status === "road_route") {
      return `<div class="route-sum" role="status" data-route-status="road_route">
        <div class="route-main"><span class="route-time">🚗 ${esc(fmtMin(route.estimated_travel_time_min))}</span>
          <span class="route-dist">(${esc(fmtKm(route.road_distance_km))} by road)</span></div>
        ${dest}
        <div class="muted route-note">Road route via OSRM · estimated drive time, approximate · traffic not included · straight-line ${esc(fmtKm(route.straight_line_km))}</div>
        <div class="muted route-note">${esc(route.disclaimer || "")}</div>
      </div>`;
    }
    // straight_line_only: never show a travel time or call it road distance
    return `<div class="route-sum route-fallback" role="status" data-route-status="straight_line_only">
      <div class="route-main"><span class="route-dist-fallback">Straight-line distance: ${esc(fmtKm(route.straight_line_km))}</span></div>
      ${dest}
      <div class="route-note">⚠️ Road route unavailable (${esc(route.error_code || "ROUTING_ERROR")}: ${esc(route.error || "OSRM unavailable")}). Travel time cannot be estimated. The dashed line is a straight line, not a road.</div>
      <div class="muted route-note">${esc(route.disclaimer || "")}</div>
    </div>`;
  }

  /* ---------------------------------------------------------------- relevant destinations panel */
  // Keeps four things visibly separate: required SIMULATED departments, the operational destination,
  // the medical destination, and (in summaryHtml) the current road route. Buttons carry
  // data-route-osm so the host page can request a route; nothing here contacts any facility.
  function destinationsHtml(dest, opts) {
    opts = opts || {};
    if (!dest) return "";
    const deps = dest.required_departments || [];
    let html = '<div class="dest-panel">';
    html += '<div class="dest-row"><span class="dest-k">Required departments (simulated):</span> ' +
      (deps.length
        ? deps.map((d) => `<span class="chip">${esc(d.department)} · simulated ext ${d.extension}</span>`).join(" ")
        : `<span class="muted">${esc(dest.message || "None determined yet.")}</span>`) + "</div>";
    const entries = dest.entries || [];
    if (entries.length) {
      html += '<div class="dest-grid">';
      for (const e of entries) {
        const title = e.relation === "medical_reference"
          ? "Medical reference (not a required department)"
          : `${e.role === "medical" ? "Medical destination" : "Operational destination"} · for ${esc(e.department)}`;
        const col = catColor(e.category);
        html += `<div class="dest-card${e.is_route_destination ? " dest-active" : ""}" style="border-left:4px solid ${col}">`;
        html += `<div class="dest-title">${title}</div>`;
        if (e.facility) {
          const f = e.facility;
          html += `<div><strong>${esc(f.name)}</strong> <span class="chip" style="color:${col}">${esc(f.category_label)}</span>` +
            `${f.potentially_outdated ? ' <span class="chip warn">potentially outdated</span>' : ""}</div>`;
          html += `<div class="muted">Verified real facility (${esc(f.data_source || "OpenStreetMap")}) · ${esc(fmtKm(f.straight_line_km))} straight-line` +
            `${e.user_selected ? " · selected" : " · nearest verified"}${e.alternatives > 1 ? ` · ${e.alternatives} verified in area` : ""}</div>`;
          html += e.is_route_destination
            ? '<div class="dest-showing">🧭 Showing road route on map</div>'
            : (opts.selectable ? `<button type="button" class="dest-route-btn" data-route-osm="${esc(f.osm_id)}">🧭 Show route here</button>` : "");
        } else {
          html += `<div class="dest-missing">⚠️ ${esc(e.message || "Could not be verified.")}</div>`;
        }
        html += "</div>";
      }
      html += "</div>";
    }
    html += `<div class="muted dest-disclaimer">${esc(dest.disclaimer || "")}</div></div>`;
    return html;
  }

  /* ---------------------------------------------------------------- shared data prep */
  function prep(m) {
    const isRealGps = m.center && m.center.location_mode === "real_gps";
    const real = (m.real_facilities || []).filter((f) => !f.simulated && f.lat != null && f.lng != null).slice(0, 15);
    const sims = isRealGps ? [] : (m.stations || []).slice(0, 6);
    const route = m.route || null;
    const dest = route && route.destination && route.status !== "unavailable" ? route.destination : null;
    const geom = route && route.status === "road_route" && Array.isArray(route.geometry) && route.geometry.length >= 2 ? route.geometry : null;
    return { isRealGps, real, sims, route, dest, geom };
  }
  function viewKey(m, P) {
    const r = m.route;
    const d = (r && r.destination) || {};
    return [m.center.lat, m.center.lng, r ? r.status : "none", d.osm_id || "", r ? r.computed_at : "", P.real.length].join("|");
  }

  /* ---------------------------------------------------------------- Leaflet renderer */
  function svgPin(color, glyph) {
    return `<svg width="30" height="42" viewBox="0 0 30 42" aria-hidden="true">
      <path d="M15 41C15 41 28 25.5 28 14.5A13 13 0 0 0 2 14.5C2 25.5 15 41 15 41Z" fill="${color}" stroke="#a50e0e" stroke-width="1.5"/>
      <circle cx="15" cy="14.5" r="6.5" fill="#fff"/>
      <text x="15" y="18.5" text-anchor="middle" font-size="10" font-weight="700" font-family="system-ui,sans-serif" fill="${color}">${glyph}</text></svg>`;
  }
  function svgFacility(cat) {
    const col = catColor(cat), meta = CATEGORY[cat] || { glyph: "?", shape: "square" };
    const s = 18, h = 9;
    let shape;
    if (meta.shape === "diamond") shape = `<polygon points="${h},1 ${s - 1},${h} ${h},${s - 1} 1,${h}" fill="${col}" stroke="#fff" stroke-width="1.5"/>`;
    else if (meta.shape === "triangle") shape = `<polygon points="${h},1 ${s - 1},${s - 2} 1,${s - 2}" fill="${col}" stroke="#fff" stroke-width="1.5"/>`;
    else shape = `<rect x="1" y="1" width="${s - 2}" height="${s - 2}" rx="3" fill="${col}" stroke="#fff" stroke-width="1.5"/>`;
    return `<svg width="${s}" height="${s}" viewBox="0 0 ${s} ${s}" aria-hidden="true">${shape}
      <text x="${h}" y="${meta.shape === "triangle" ? 14 : 12.5}" text-anchor="middle" font-size="9" font-weight="700" font-family="system-ui,sans-serif" fill="#fff">${meta.glyph}</text></svg>`;
  }
  const SVG_CALLER = `<svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
      <circle cx="11" cy="11" r="10" fill="${ROUTE_BLUE}" fill-opacity="0.18"/>
      <circle cx="11" cy="11" r="6.5" fill="${ROUTE_BLUE}" stroke="#fff" stroke-width="2.5"/></svg>`;
  const SVG_SIM = `<svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">
      <circle cx="13" cy="13" r="11" fill="#fff" fill-opacity="0.75" stroke="#5f6368" stroke-width="1.5" stroke-dasharray="3 2"/>
      <text x="13" y="16" text-anchor="middle" font-size="7.5" font-weight="700" font-family="system-ui,sans-serif" fill="#5f6368">SIM</text></svg>`;

  function LeafletView(host, opts) {
    const L = global.L;
    host.innerHTML = '<div class="leaflet-host" role="region" aria-label="Map with road route"></div><p class="map-tile-note muted" hidden></p>';
    const mapEl = host.querySelector(".leaflet-host");
    const tileNote = host.querySelector(".map-tile-note");
    const map = L.map(mapEl, { zoomControl: true, attributionControl: true, scrollWheelZoom: false });
    let tileErrors = 0;
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors · Routing: <a href="https://project-osrm.org/" target="_blank" rel="noopener">OSRM</a>',
    }).on("tileerror", () => {
      if (++tileErrors === 3) {
        tileNote.hidden = false;
        tileNote.textContent = "Map tiles unavailable (offline?). Markers and the route are still drawn, without street background.";
      }
    }).addTo(map);
    const layer = L.layerGroup().addTo(map);
    let lastKey = null;

    function render(m) {
      layer.clearLayers();
      const P = prep(m);
      const c = [m.center.lat, m.center.lng];
      const boundsPts = [c];

      for (const sObj of P.sims) {
        L.marker([sObj.lat, sObj.lng], { icon: L.divIcon({ className: "rk-icon", html: SVG_SIM, iconSize: [26, 26], iconAnchor: [13, 13] }), keyboard: false })
          .bindTooltip(`[SIMULATED DEMO STATION — not a real facility, cannot be routed to] ${esc(sObj.name)}`)
          .addTo(layer);
      }

      if (P.geom) {
        const line = P.geom.map((p) => [p[0], p[1]]);
        L.polyline(line, { color: ROUTE_OUTLINE, weight: 11, opacity: 0.9, lineJoin: "round", lineCap: "round", interactive: false }).addTo(layer);
        L.polyline(line, { color: ROUTE_CASING, weight: 9, opacity: 1, lineJoin: "round", lineCap: "round", interactive: false }).addTo(layer);
        L.polyline(line, { color: ROUTE_BLUE, weight: 6, opacity: 1, lineJoin: "round", lineCap: "round", className: "rk-route-line" })
          .bindTooltip(`Road route · ${fmtMin(P.route.estimated_travel_time_min)} · ${fmtKm(P.route.road_distance_km)} (OSRM, approximate)`, { sticky: true })
          .addTo(layer);
        // Dotted connectors from the exact points to where OSRM snapped onto the road (as Google Maps does)
        const dotted = { color: "#5f6368", weight: 3, dashArray: "1 7", lineCap: "round", interactive: false };
        L.polyline([c, line[0]], dotted).addTo(layer);
        if (P.dest) L.polyline([line[line.length - 1], [P.dest.lat, P.dest.lng]], dotted).addTo(layer);
        line.forEach((p) => boundsPts.push(p));
      } else if (P.dest && P.route.status === "straight_line_only") {
        const mid = [(c[0] + P.dest.lat) / 2, (c[1] + P.dest.lng) / 2];
        L.polyline([c, [P.dest.lat, P.dest.lng]], { color: "#5f6368", weight: 3, dashArray: "8 8", interactive: false }).addTo(layer);
        L.marker(mid, { opacity: 0, keyboard: false, interactive: false })
          .bindTooltip(`Straight-line distance: ${fmtKm(P.route.straight_line_km)} (not a road route)`, { permanent: true, direction: "center", className: "rk-straight-tip" })
          .addTo(layer);
      }

      for (const f of P.real) {
        if (P.dest && P.dest.osm_id === f.osm_id) continue;
        const catLabel = (CATEGORY[f.category] || {}).label || f.category;
        const mk = L.marker([f.lat, f.lng], {
          icon: L.divIcon({ className: "rk-icon", html: svgFacility(f.category), iconSize: [18, 18], iconAnchor: [9, 9] }),
          title: `${f.name} (${catLabel})`,
        }).bindTooltip(`${esc(f.name)} · ${esc(catLabel)} · verified OSM · ${fmtKm(f.straight_line_km)} straight-line${opts.onSelect ? " · click to route" : ""}`);
        if (opts.onSelect) mk.on("click", () => opts.onSelect(f.osm_id));
        mk.addTo(layer);
        if (!P.geom && !P.dest) boundsPts.push([f.lat, f.lng]);
      }

      if (P.dest) {
        L.marker([P.dest.lat, P.dest.lng], {
          icon: L.divIcon({ className: "rk-icon rk-dest", html: svgPin(DEST_RED, (CATEGORY[P.dest.category] || {}).glyph || "•"), iconSize: [30, 42], iconAnchor: [15, 41], tooltipAnchor: [0, -36] }),
          zIndexOffset: 1000,
          title: `Destination: ${P.dest.name}`,
        }).bindTooltip(`<strong>${esc(P.dest.name)}</strong><br>${esc(P.dest.category_label)} · verified real facility (OSM)`, { direction: "top" }).addTo(layer);
        boundsPts.push([P.dest.lat, P.dest.lng]);
      }
      L.marker(c, {
        icon: L.divIcon({ className: "rk-icon rk-caller", html: SVG_CALLER, iconSize: [22, 22], iconAnchor: [11, 11] }),
        zIndexOffset: 1100,
        title: "Caller location (start)",
      }).bindTooltip(`Start: ${esc(m.center.label || "Caller")}${m.center.is_demo ? " (demo location)" : ""}`).addTo(layer);

      // Re-fit only when the route/destination/origin changes, so turns don't reset the user's zoom
      const key = viewKey(m, P);
      if (key !== lastKey) {
        lastKey = key;
        if (boundsPts.length > 1) map.fitBounds(L.latLngBounds(boundsPts), { padding: [36, 36], maxZoom: 17 });
        else map.setView(c, 15);
      }
      setTimeout(() => map.invalidateSize(), 0);
    }
    return { render, kind: "leaflet" };
  }

  /* ---------------------------------------------------------------- SVG fallback renderer */
  function SvgView(host) {
    function render(m) {
      const P = prep(m);
      const W = 360, H = 260, pad = 26;
      const pts = [[m.center.lat, m.center.lng]];
      if (P.geom) P.geom.forEach((p) => pts.push(p));
      if (P.dest) pts.push([P.dest.lat, P.dest.lng]);
      if (!P.geom && !P.dest) P.real.forEach((f) => pts.push([f.lat, f.lng]));
      P.sims.forEach((sObj) => pts.push([sObj.lat, sObj.lng]));
      const k = Math.cos((m.center.lat * Math.PI) / 180);
      const lats = pts.map((p) => p[0]), xs = pts.map((p) => p[1] * k);
      const minLat = Math.min(...lats), maxLat = Math.max(...lats), minX = Math.min(...xs), maxX = Math.max(...xs);
      const span = Math.max(0.002, maxLat - minLat, maxX - minX);
      const s = Math.min((W - 2 * pad) / span, (H - 2 * pad) / span);
      const cx = (minX + maxX) / 2, cy = (minLat + maxLat) / 2;
      const X = (lat, lng) => W / 2 + (lng * k - cx) * s, Y = (lat) => H / 2 - (lat - cy) * s;
      let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Route map (offline fallback, no street background)">`;
      svg += `<rect x="0" y="0" width="${W}" height="${H}" rx="8" fill="none" stroke="var(--line)"/>`;
      for (const sObj of P.sims) {
        svg += `<circle cx="${X(sObj.lat, sObj.lng)}" cy="${Y(sObj.lat)}" r="6" fill="none" stroke="#5f6368" stroke-width="1.5" stroke-dasharray="2 2"><title>[SIMULATED DEMO STATION — not a real facility] ${esc(sObj.name)}</title></circle>`;
      }
      if (P.geom) {
        const d = P.geom.map((p, i) => `${i ? "L" : "M"}${X(p[0], p[1]).toFixed(1)},${Y(p[0]).toFixed(1)}`).join(" ");
        svg += `<path d="${d}" fill="none" stroke="${ROUTE_OUTLINE}" stroke-width="8" stroke-linejoin="round" stroke-linecap="round"/>`;
        svg += `<path d="${d}" fill="none" stroke="${ROUTE_CASING}" stroke-width="6.5" stroke-linejoin="round" stroke-linecap="round"/>`;
        svg += `<path class="rk-route-path" d="${d}" fill="none" stroke="${ROUTE_BLUE}" stroke-width="4.5" stroke-linejoin="round" stroke-linecap="round"><title>Road route (OSRM)</title></path>`;
      } else if (P.dest && P.route.status === "straight_line_only") {
        const x1 = X(m.center.lat, m.center.lng), y1 = Y(m.center.lat), x2 = X(P.dest.lat, P.dest.lng), y2 = Y(P.dest.lat);
        svg += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#5f6368" stroke-width="2" stroke-dasharray="6 5"/>`;
        svg += `<text x="${(x1 + x2) / 2 + 6}" y="${(y1 + y2) / 2 - 6}" font-size="10" fill="var(--ink)">Straight-line distance: ${esc(fmtKm(P.route.straight_line_km))}</text>`;
      }
      for (const f of P.real) {
        if (P.dest && P.dest.osm_id === f.osm_id) continue;
        const x = X(f.lat, f.lng), y = Y(f.lat), col = catColor(f.category), shp = (CATEGORY[f.category] || {}).shape;
        const t = `<title>${esc(f.name)} (${esc((CATEGORY[f.category] || {}).label || f.category)}, verified OSM)</title>`;
        if (shp === "square") svg += `<rect x="${x - 5}" y="${y - 5}" width="10" height="10" rx="2" fill="${col}">${t}</rect>`;
        else if (shp === "diamond") svg += `<polygon points="${x},${y - 6} ${x + 6},${y} ${x},${y + 6} ${x - 6},${y}" fill="${col}">${t}</polygon>`;
        else svg += `<polygon points="${x},${y - 6} ${x + 6},${y + 5} ${x - 6},${y + 5}" fill="${col}">${t}</polygon>`;
      }
      if (P.dest) {
        const x = X(P.dest.lat, P.dest.lng), y = Y(P.dest.lat);
        svg += `<path d="M${x} ${y} C ${x} ${y} ${x + 9} ${y - 11} ${x + 9} ${y - 18} A 9 9 0 0 0 ${x - 9} ${y - 18} C ${x - 9} ${y - 11} ${x} ${y} ${x} ${y} Z" fill="${DEST_RED}" stroke="#a50e0e"/>`;
        svg += `<circle cx="${x}" cy="${y - 18}" r="3.5" fill="#fff"/>`;
        svg += `<text x="${x + 12}" y="${y - 14}" font-size="10" font-weight="600" fill="var(--ink)">${esc(String(P.dest.name).slice(0, 26))}</text>`;
      }
      const ccx = X(m.center.lat, m.center.lng), ccy = Y(m.center.lat);
      svg += `<circle cx="${ccx}" cy="${ccy}" r="9" fill="${ROUTE_BLUE}" fill-opacity="0.18"/><circle cx="${ccx}" cy="${ccy}" r="5.5" fill="${ROUTE_BLUE}" stroke="#fff" stroke-width="2"/>`;
      svg += `<text x="8" y="${H - 8}" font-size="9.5" fill="var(--muted)">● Start · 📍 Destination · ■ Hospital ◆ Police ▲ Fire (verified OSM)${P.isRealGps ? "" : " · ◌ Simulated demo"} · N ↑</text></svg>`;
      host.innerHTML = svg + '<p class="muted" style="font-size:11px;margin:4px 0 0">Offline fallback map (street background unavailable).</p>';
    }
    return { render, kind: "svg" };
  }

  /* ---------------------------------------------------------------- public API */
  function create(host, opts) {
    opts = opts || {};
    let view = null;
    function ensure() {
      if (view) return view;
      try {
        view = global.L && typeof global.L.map === "function" && !opts.forceSvg ? LeafletView(host, opts) : SvgView(host);
      } catch (e) {
        view = SvgView(host);
      }
      return view;
    }
    return {
      render(m) {
        if (!m || !m.center || m.center.lat == null) {
          view = null;
          host.innerHTML = '<p class="muted">Map appears once a location is known.</p>';
          return;
        }
        ensure().render(m);
      },
      get kind() { return view ? view.kind : null; },
    };
  }

  const DEST_CSS = `
.dest-panel { margin: 8px 0; }
.dest-row { margin-bottom: 6px; }
.dest-k { font-size: 12px; font-weight: 700; color: var(--muted); text-transform: uppercase; }
.dest-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 8px; }
.dest-card { border: 1px solid var(--line); border-radius: 8px; padding: 7px 9px; min-width: 0; overflow-wrap: anywhere; }
.dest-card.dest-active { box-shadow: 0 0 0 2px ${ROUTE_BLUE} inset; }
.dest-title { font-size: 11px; font-weight: 700; text-transform: uppercase; color: var(--muted); margin-bottom: 3px; }
.dest-missing { color: var(--warn-ink, #6b4300); background: var(--warn-bg, #fff3d1); border-radius: 6px; padding: 4px 6px; font-size: 13px; }
.dest-showing { color: ${ROUTE_BLUE}; font-weight: 600; font-size: 13px; margin-top: 3px; }
.dest-route-btn { margin-top: 4px; }
.dest-disclaimer { font-size: 11.5px; margin-top: 6px; }`;
  try {
    const st = document.createElement("style");
    st.textContent = DEST_CSS;
    document.head.appendChild(st);
  } catch (e) { /* non-browser */ }

  global.RakshaRouteMap = { create, summaryHtml, destinationsHtml, fmtMin, fmtKm, CATEGORY };
})(window);
