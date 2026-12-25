import { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';

const FILTERS = [
  ['all', 'Everything'], ['5', '5★'], ['4', '4★+'],
  ['sharp', 'sharp'], ['rich', 'rich'], ['fried', 'fried'],
  ['dessert', 'dessert'], ['breakfast', 'breakfast'], ['chicken', 'chicken'],
  ['unrated', 'Unrated']
];

const SUGGESTIONS = ['sharp', 'mapo', 'dessert', 'chicken', 'breakfast', 'naan'];

const HONEYSUCKLE_PICKS = [
  { rank: '1', name: 'Fried tofu & beef mapo', desc: 'cucumber · daikon · crispy chilli oil', stars: 5 },
  { rank: '2', name: 'Smoked beef salad', desc: 'lemongrass · sweet potato noodles · herbs · green nahm jim', stars: 5 },
  { rank: '3', name: 'Sweet corn & potato pancakes, mojo mayo & S & P octopus', desc: 'the round golden one with the green sauce', stars: 5 },
  { rank: '4', name: 'Korean fried chicken', desc: 'chojang · sesame · spring onion', stars: 4 },
  { rank: '5', name: 'Duck spring roll', desc: 'tamarind chutney', stars: 3 },
  { rank: '6', name: 'Scallop, wood ear & shiitake', desc: 'fennel · orange · honey miso vinaigrette · wakame', stars: 3 },
  { rank: '7', name: 'Pork bánh mì dumplings', desc: 'pickles · chilli · crispy pig\'s ears', stars: 3 },
  { rank: '8', name: 'Charcoal toast with prawn', desc: 'sesame · cucumber · tobiko', stars: 3 },
  { rank: '+', name: 'Fried coconut & white chocolate custard', desc: 'sweet corn · miso butterscotch · cornflakes · the dessert', stars: 5 }
];

const RULES = [
  ['Sharp cuts rich — and the more you eat, the more it matters.', 'Every five so far had an acid, herb or chilli top note cutting through something fat — green nahm jim, mojo mayo, crispy chilli oil. The threes were the rich fried ones carried by a sweet sauce. Across a banquet or a tasting menu the sharp notes reset the palate: the Pepsi sip test says a sweeter drink wins bite one, and the other one wins the can.'],
  ['Mushrooms are conditional.', 'On a pizza or in a carbonara, yes. Otherwise leave them off. (Testing.)'],
  ['Fish should be the least fishy thing on the plate.', 'Aromatics do the work: fat, acid, lemon, dill.'],
  ['Sweet is fine when something pulls it back.', 'A bitter apple under the caramel. The sweetness shouldn\'t be what\'s for dinner.'],
  ['Breakfast is savoury.', 'It\'s about the protein in the morning. A sweet crêpe isn\'t it.']
];

function starsStr(n) {
  return '★'.repeat(n) + '☆'.repeat(5 - n);
}

function escHtml(s) {
  return String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

const fold = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

function dishScore(d, tokens) {
  const nm = fold(d.name);
  const ven = fold((d.venue || '') + ' ' + (d.area || ''));
  const desc = fold(d.desc);
  const notes = fold(d.notes);
  const flav = fold((d.flavour || []).join(' '));
  let s = 1;
  for (const t of tokens) {
    let h = 0;
    if (nm.includes(t)) h = Math.max(h, 7);
    if (flav.includes(t)) h = Math.max(h, 4);
    if (ven.includes(t)) h = Math.max(h, 3);
    if (desc.includes(t)) h = Math.max(h, 2);
    if (notes.includes(t)) h = Math.max(h, 1);
    if (!h) return 0;
    s += h;
  }
  return s + (d.stars || 0) * 0.15;
}

function passesFilter(d, filter) {
  if (filter === 'all') return true;
  if (filter === 'unrated') return !!d.unrated;
  if (filter === '5') return d.stars === 5;
  if (filter === '4') return d.stars >= 4;
  const hay = fold(d.name + ' ' + (d.venue || '') + ' ' + (d.area || '') + ' ' + (d.flavour || []).join(' ') + ' ' + (d.desc || '') + ' ' + (d.notes || ''));
  return hay.includes(fold(filter));
}

function haversine(la1, lo1, la2, lo2) {
  const R = 6371;
  const dLa = (la2 - la1) * Math.PI / 180;
  const dLo = (lo2 - lo1) * Math.PI / 180;
  const a = Math.sin(dLa / 2) ** 2 + Math.cos(la1 * Math.PI / 180) * Math.cos(la2 * Math.PI / 180) * Math.sin(dLo / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(a));
}

function pinIcon(text, cls) {
  return L.divIcon({
    className: '',
    iconSize: [40, 40],
    iconAnchor: [20, 20],
    html: `<div class="pin ${cls || ''}">${text}</div>`
  });
}

function popupHtml(v, hits) {
  let body;
  if (hits && hits.length) {
    body = hits.map(h => `<div class="pop-dish">${h.rating} ${escHtml(h.name)}</div>`).join('');
  } else if (v.best) {
    const lead = v.best <= 2 ? 'Skip' : 'Order';
    body = `<div>${lead}: <b>${escHtml(v.topDish)}</b> ${v.topRating}</div>`;
    if (v.fives && v.fives.length > 1) body += `<div class="pop-sub">Also 5★: ${v.fives.slice(1).map(escHtml).join(' · ')}</div>`;
    else body += `<div class="pop-sub">${v.n} ${v.n === 1 ? 'dish' : 'dishes'} rated</div>`;
  } else {
    body = '<div>unrated</div>';
  }
  return `<div class="pop">
    <div class="pop-head"><b>${escHtml(v.name)}</b> · ${escHtml(v.area)}</div>
    <div class="pop-body">${body}</div>
    <div class="pop-foot"><a target="_blank" rel="noopener" href="https://www.google.com/maps/dir/?api=1&destination=${v.lat},${v.lon}">Directions →</a></div>
  </div>`;
}

function DishLine({ d }) {
  return (
    <div className="tdish">
      <div className="row-top">
        <span className="stars">{d.rating}</span>
        <span className="hname">{d.name}</span>
        {d.price != null && <span className="tdprice">${d.price}</span>}
      </div>
      {d.desc && <div className="tdesc">{d.desc.replace(/\*\*/g, '')}</div>}
    </div>
  );
}

function SearchIcon() {
  return (
    <svg className="icon" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <circle cx="9" cy="9" r="5.5" stroke="currentColor" strokeWidth="1.6" />
      <path d="M13.2 13.2 17 17" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

function PinIcon() {
  return (
    <svg className="icon" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M10 2.5c-3 0-5.4 2.4-5.4 5.4 0 4 5.4 9.6 5.4 9.6s5.4-5.6 5.4-9.6c0-3-2.4-5.4-5.4-5.4Z" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
      <circle cx="10" cy="8" r="1.9" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}

function ArrowIcon() {
  return (
    <svg className="icon arrow" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M4.5 10h10m0 0-3.8-3.8M14.5 10l-3.8 3.8" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function App() {
  const [dishes, setDishes] = useState([]);
  const [view, setView] = useState(() => (window.location.hash === '#card' ? 'card' : 'explore'));
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState('all');
  const [userPos, setUserPos] = useState(null);
  const [copied, setCopied] = useState(false);
  const [openVenue, setOpenVenue] = useState(null);

  const inputRef = useRef(null);
  const mapEl = useRef(null);
  const mapRef = useRef(null);
  const markers = useRef({});
  const userDot = useRef(null);
  const fitKey = useRef('');

  /* data — one file. Places are derived from the dishes, no venue stats. */
  useEffect(() => {
    let alive = true;
    fetch('./dishes.json').then(r => r.json()).then(d => { if (alive) setDishes(d); }).catch(() => {});
    return () => { alive = false; };
  }, []);

  /* a place = its 5-star dishes. Sorted by best dish, then how many fives, then depth. */
  const venues = useMemo(() => {
    const m = new Map();
    dishes.forEach(d => {
      if (!d.venue) return;
      let v = m.get(d.venue);
      if (!v) { v = { name: d.venue, area: d.area, lat: d.lat, lon: d.lon, items: [] }; m.set(d.venue, v); }
      v.items.push(d);
    });
    const byStars = (a, b) => (b.stars - a.stars) || (((a.flavour || []).includes('dessert') ? 1 : 0) - ((b.flavour || []).includes('dessert') ? 1 : 0)) || a.name.localeCompare(b.name);
    return [...m.values()].map(v => {
      const rated = v.items.filter(d => d.stars > 0).sort(byStars);
      const top = rated[0];
      const fives = rated.filter(d => d.stars === 5);
      return { name: v.name, area: v.area, lat: v.lat, lon: v.lon, n: v.items.length, best: top ? top.stars : 0, topDish: top ? top.name : '', topRating: top ? top.rating : '', rated, fives: fives.map(d => d.name) };
    }).sort((a, b) => (b.best - a.best) || (b.fives.length - a.fives.length) || (b.n - a.n) || a.name.localeCompare(b.name));
  }, [dishes]);

  /* hash routing */
  useEffect(() => {
    const onHash = () => setView(window.location.hash === '#card' ? 'card' : 'explore');
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const go = (next) => {
    setView(next);
    window.history.replaceState(null, '', next === 'card' ? '#card' : window.location.pathname + window.location.search);
  };

  /* default map view: the densest cluster of places (Sunshine Coast), not the whole country */
  const fitHome = () => {
    const map = mapRef.current;
    if (!map) return;
    const pts = venues.filter(v => v.lat != null);
    if (!pts.length) return;
    let best = [];
    pts.forEach(a => {
      const near = pts.filter(b => haversine(a.lat, a.lon, b.lat, b.lon) <= 40);
      if (near.length > best.length) best = near;
    });
    map.fitBounds(best.map(v => [v.lat, v.lon]), { padding: [40, 40], maxZoom: 12 });
  };

  /* leaflet map init (once venues arrive) */
  useEffect(() => {
    if (mapRef.current || !mapEl.current || !venues.length) return;
    const map = L.map(mapEl.current, { zoomControl: false, attributionControl: true }).setView([-26.8, 153.05], 10);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19
    }).addTo(map);
    L.control.zoom({ position: 'bottomright' }).addTo(map);
    venues.forEach(v => {
      if (v.lat == null) return;
      const m = L.marker([v.lat, v.lon], { icon: pinIcon(v.n ? v.best : '—', v.best === 5 ? '' : 'small'), riseOnHover: true }).addTo(map);
      m.bindPopup('');
      markers.current[v.name] = m;
    });
    fitHome();
    mapRef.current = map;
  }, [venues]);

  /* results model */
  const { active, scored, byVenue } = useMemo(() => {
    const tk = q.trim().split(/\s+/).filter(Boolean).map(fold);
    const act = tk.length > 0 || filter !== 'all';
    const sc = dishes.filter(d => passesFilter(d, filter)).map(d => ({ d, s: tk.length ? dishScore(d, tk) : 1 })).filter(x => x.s > 0);
    const bv = {};
    sc.forEach(({ d, s }) => { if (d.venue) (bv[d.venue] = bv[d.venue] || []).push({ d, s }); });
    Object.values(bv).forEach(a => a.sort((x, y) => (y.s - x.s) || (y.d.stars - x.d.stars) || x.d.name.localeCompare(y.d.name)));
    return { active: act, scored: sc, byVenue: bv };
  }, [dishes, q, filter]);

  /* sync map pins + popups with results */
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !dishes.length || !venues.length || view !== 'explore') return;
    venues.forEach(v => {
      const m = markers.current[v.name];
      if (!m || v.lat == null) return;
      const hits = byVenue[v.name] || [];
      if (!active) {
        m.setIcon(pinIcon(v.n ? v.best : '—', v.best === 5 ? '' : 'small'));
        m.setOpacity(1);
        m.setPopupContent(popupHtml(v, null));
      } else if (!hits.length) {
        m.setIcon(pinIcon('·', 'small dot'));
        m.setOpacity(0.35);
        m.setPopupContent(popupHtml(v, null));
      } else {
        m.setIcon(pinIcon(String(hits.length), ''));
        m.setOpacity(1);
        m.setPopupContent(popupHtml(v, hits.map(h => h.d)));
      }
    });
    if (active) {
      const hitVenues = venues.filter(v => (byVenue[v.name] || []).length && v.lat != null);
      const names = hitVenues.map(v => v.name).sort().join('|');
      if (names && names !== fitKey.current) {
        fitKey.current = names;
        if (hitVenues.length > 1) map.fitBounds(hitVenues.map(v => [v.lat, v.lon]), { padding: [70, 70], maxZoom: 12 });
        else if (hitVenues.length === 1) map.setView([hitVenues[0].lat, hitVenues[0].lon], 13);
      }
    } else if (fitKey.current !== '') {
      fitKey.current = '';
      fitHome();
    }
  }, [dishes, venues, q, filter, view, byVenue, active]);

  useEffect(() => {
    if (view === 'explore') setTimeout(() => mapRef.current && mapRef.current.invalidateSize(), 40);
  }, [view]);

  /* "/" focuses search */
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === '/' && view === 'explore' && document.activeElement !== inputRef.current && !/input|textarea/i.test(document.activeElement?.tagName || '')) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [view]);

  const locate = () => {
    if (!navigator.geolocation || !mapRef.current) return;
    navigator.geolocation.getCurrentPosition((p) => {
      const pos = [p.coords.latitude, p.coords.longitude];
      setUserPos(pos);
      if (userDot.current) userDot.current.remove();
      userDot.current = L.circleMarker(pos, { radius: 6, color: '#fff', weight: 2, fillColor: '#1a7f5a', fillOpacity: 1 }).addTo(mapRef.current);
      mapRef.current.setView(pos, 12);
    }, () => {}, { timeout: 8000 });
  };

  const focusVenue = (v) => {
    setOpenVenue(v.name);
    const m = markers.current[v.name];
    if (!m || !mapRef.current) return;
    mapRef.current.setView([v.lat, v.lon], 15, { animate: true });
    m.openPopup();
  };

  const copyLink = async () => {
    const link = window.location.origin + window.location.pathname + '#card';
    try { await navigator.clipboard.writeText(link); setCopied(true); setTimeout(() => setCopied(false), 1800); } catch { /* noop */ }
  };

  const sortedVenues = useMemo(() => {
    const vs = venues.slice();
    if (userPos) vs.sort((a, b) => haversine(userPos[0], userPos[1], a.lat, a.lon) - haversine(userPos[0], userPos[1], b.lat, b.lon));
    return vs;
  }, [venues, userPos]);

  const totalHits = scored.filter(x => x.d.venue).length;
  const groupScore = (n) => Math.max.apply(null, byVenue[n].map(x => x.s));
  const groupNames = Object.keys(byVenue).sort((a, b) => (groupScore(b) - groupScore(a)) || (byVenue[b].length - byVenue[a].length));

  let countText = '';
  if (active) countText = `${totalHits} ${totalHits === 1 ? 'dish' : 'dishes'} · ${groupNames.length} ${groupNames.length === 1 ? 'place' : 'places'}${q.trim() ? ` for “${q.trim()}”` : ''}`;
  else countText = `${dishes.length} dishes · ${venues.length} places`;

  const ratedDishes = dishes.filter(d => !d.unrated).length;
  const ratedPlaces = venues.filter(v => v.n > 0).length;
  const fives = dishes.filter(d => d.stars === 5).length;

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">✦</span>
          <span className="brand-name">Nate&rsquo;s Palate</span>
          <span className="brand-tag">personal</span>
        </div>
        <nav className="tabs" role="tablist" aria-label="Views">
          <button role="tab" aria-selected={view === 'explore'} className="tab" onClick={() => go('explore')}>Explore</button>
          <button role="tab" aria-selected={view === 'card'} className="tab" onClick={() => go('card')}>The Card</button>
        </nav>
      </header>

      {/* ---------------- EXPLORE ---------------- */}
      <section className={`view explore ${view === 'explore' ? 'on' : ''}`} aria-hidden={view !== 'explore'}>
        <div className="panel">
          <div className="panel-head">
            <div className="eyebrow">Nate&rsquo;s Palate <span className="dot">·</span> Sunshine Coast</div>
            <h1 className="ptitle">Where I&rsquo;d eat.<span className="ptitle-sub">What I&rsquo;d order.</span></h1>
          </div>

          <div className="searchwrap">
            <SearchIcon />
            <input
              ref={inputRef}
              type="search"
              value={q}
              onChange={(e) => { setQ(e.target.value); if (e.target.value) setOpenVenue(null); }}
              onKeyDown={(e) => { if (e.key === 'Escape') setQ(''); }}
              placeholder="Search dishes, flavours, places…"
              aria-label="Search dishes and places"
              autoComplete="off"
            />
            {q ? (
              <button className="clear" onClick={() => { setQ(''); inputRef.current?.focus(); }} aria-label="Clear search">×</button>
            ) : (
              <span className="slash">/</span>
            )}
          </div>

          <div className="chips">
            {FILTERS.filter(([v]) => v !== 'unrated' || dishes.some(d => d.unrated)).map(([v, l]) => (
              <button key={v} className={`chip ${filter === v ? 'on' : ''}`} onClick={() => { setFilter(v); setOpenVenue(null); }}>{l}</button>
            ))}
          </div>

          <div className="tools">
            <button className="btn" onClick={locate}><PinIcon />Use my location</button>
            <span className="count">{countText}</span>
          </div>

          <div className="results">
            {!dishes.length && <div className="empty">Loading the ledger…</div>}

            {!!dishes.length && !active && openVenue && (() => {
              const v = venues.find(x => x.name === openVenue);
              if (!v) return null;
              const order = v.rated.filter(d => d.stars >= 4);
              const fine = v.rated.filter(d => d.stars >= 3 && d.stars < 4);
              const skip = v.rated.filter(d => d.stars < 3);
              return (
                <div className="ticket">
                  <button className="btn small" onClick={() => setOpenVenue(null)}>← All places</button>
                  <h2 className="tname">{v.name}</h2>
                  <div className="tmeta">{v.area} · {v.n} {v.n === 1 ? 'dish' : 'dishes'} rated{v.fives.length ? ` · ${v.fives.length} five${v.fives.length === 1 ? '' : 's'}` : ''}</div>
                  <a className="tdir" target="_blank" rel="noopener" href={`https://www.google.com/maps/dir/?api=1&destination=${v.lat},${v.lon}`}>Directions →</a>
                  {order.length > 0 && <div className="tg-label">Order</div>}
                  {order.map(d => <DishLine key={d.name} d={d} />)}
                  {fine.length > 0 && <div className="tg-label">Fine</div>}
                  {fine.map(d => <DishLine key={d.name} d={d} />)}
                  {skip.length > 0 && <div className="tg-label">Skip</div>}
                  {skip.map(d => <DishLine key={d.name} d={d} />)}
                </div>
              );
            })()}

            {!!dishes.length && !active && !openVenue && sortedVenues.map(v => {
              let dist = '';
              if (userPos && v.lat != null) {
                const km = haversine(userPos[0], userPos[1], v.lat, v.lon);
                dist = ' · ' + (km < 1 ? `${Math.round(km * 1000)} m` : `${km.toFixed(1)} km`);
              }
              const pill = v.fives.length > 1 ? `${v.fives.length} × 5★` : `${v.best}★`;
              return (
                <button key={v.name} className="row venue" onClick={() => focusVenue(v)}>
                  <div className="row-top">
                    <span className="vname">{v.name}</span>
                    {v.best > 0 && <span className={`pill ${v.fives.length ? 'gold' : 'grey'}`}>{pill}</span>}
                  </div>
                  <div className="vmeta">{v.area}{dist} · {v.n} {v.n === 1 ? 'dish' : 'dishes'}</div>
                  <div className="vorder">
                    <span className="olabel">{v.fives.length ? 'Order' : 'Best'}</span>
                    {v.fives.length ? v.fives.join(' · ') : v.topDish}
                  </div>
                  <ArrowIcon />
                </button>
              );
            })}

            {!!dishes.length && active && totalHits === 0 && (
              <div className="empty">
                <p>No dishes matched {q.trim() ? <>“<b>{q.trim()}</b>”</> : <>that filter</>}.</p>
                <div className="suggest">
                  {SUGGESTIONS.map(s => (
                    <button key={s} className="chip" onClick={() => { setFilter('all'); setQ(s); }}>{s}</button>
                  ))}
                </div>
              </div>
            )}

            {active && groupNames.map(vn => {
              const v = venues.find(x => x.name === vn);
              return (
                <div key={vn} className="group">
                  <div className="grouplabel">{vn}{v ? ` · ${v.area}` : ''}</div>
                  {byVenue[vn].map(({ d }) => (
                    <button key={d.name} className="row hit" onClick={() => v && focusVenue(v)}>
                      <div className="row-top">
                        {d.rating ? <span className="stars">{d.rating}</span> : <span className="unrated">unrated</span>}
                        <span className="hname">{d.name}</span>
                      </div>
                      {(d.desc || d.notes) && <div className="hdesc">{d.desc || d.notes}</div>}
                      {!!(d.flavour || []).length && (
                        <div className="tags">{d.flavour.map(f => <span key={f} className="tag">{f}</span>)}</div>
                      )}
                      <ArrowIcon />
                    </button>
                  ))}
                </div>
              );
            })}

            <p className="disclaimer">My personal ratings of the dishes I&rsquo;ve eaten — not a crowd score, not a population experience. One palate only. My omakase for each restaurant.</p>
          </div>
        </div>
        <div className="mapwrap">
          <div ref={mapEl} className="map" />
        </div>
      </section>

      {/* ---------------- CARD ---------------- */}
      <section className={`view cardview ${view === 'card' ? 'on' : ''}`} aria-hidden={view !== 'card'}>
        <div className="cardwrap">
          <div className="card-bar">
            <p className="eyebrow">Nate&rsquo;s Palate · Sunshine Coast</p>
            <button className="btn small" onClick={copyLink}>{copied ? 'Link copied' : 'Copy link'}</button>
          </div>
          <h1 className="card-h1">I judge a dish by where the flavour <em>peaks</em> — and whether it leaves room for the rest.</h1>
          <p className="lede">Not whether a flavour is there, but whether the cook put it in the right place. Sharp cuts rich. Sweet needs something bitter holding it back. A plate earns a five when the whole thing is doing something you&rsquo;d only notice if you tasted the parts separately.</p>

          <hr />

          <h2>If I&rsquo;m at Honeysuckle, I&rsquo;m ordering</h2>
          <div className="picks">
            {HONEYSUCKLE_PICKS.map(p => (
              <div key={p.name} className="pick">
                <span className="num">{p.rank}</span>
                <span className="dish"><b>{p.name}</b><small>{p.desc}</small></span>
                <span className="stars">{starsStr(p.stars)}</span>
              </div>
            ))}
          </div>

          <hr />

          <h2>The rules so far</h2>
          {RULES.map(([head, body]) => (
            <p key={head} className="rule"><b>{head}</b><span>{body}</span></p>
          ))}

          <hr />

          <div className="facts">
            <div className="fact"><strong>{ratedDishes}</strong><span>dishes rated</span></div>
            <div className="fact"><strong>{ratedPlaces}</strong><span>places rated</span></div>
            <div className="fact"><strong>{fives}</strong><span>fives so far</span></div>
          </div>

          <div className="ask">
            <p>Send me the menu. I&rsquo;ll tell you what I&rsquo;d order.</p>
            <small>Personal palate — dish ratings in plain files on my own machine, no app, no account. Yours for the asking.</small>
          </div>

          <p className="cardfoot">Nate&rsquo;s Palate · v0 · 25 Dec 2026 · <button className="linkbtn" onClick={() => go('explore')}>← explore the palate</button></p>
          <p className="disclaimer">Personal ratings of the dishes I&rsquo;ve eaten — not a crowd score, not a population experience. This is my omakase for each restaurant.</p>
        </div>
      </section>
    </div>
  );
}
