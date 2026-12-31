/* AutoCare Express – Shared Runtime: Location-First UX, CSRF, Auth Nav, Theme, i18n, Toasts */

function esc(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function getCsrfToken() {
  const m = document.querySelector('meta[name="csrf-token"]');
  return m ? m.getAttribute('content') : '';
}

function val(id) {
  const el = document.getElementById(id);
  return el ? el.value.trim() : '';
}

function fmtINR(amount) {
  const n = Number(amount || 0);
  return '₹' + n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

async function api(url, body = null, method = 'POST') {
  try {
    const opts = { method, credentials: 'same-origin', headers: { 'X-CSRFToken': getCsrfToken() } };
    if (body instanceof FormData) {
      opts.body = body;
    } else if (body !== null && method !== 'GET' && method !== 'DELETE') {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(url, opts);
    const ct = (res.headers.get('content-type') || '').toLowerCase();
    if (ct.includes('application/json')) {
      return await res.json();
    }
    if (res.status === 401 || res.redirected) {
      return { success: false, status: res.status, message: 'Authentication required. Please sign in to continue.' };
    }
    if (res.status === 400) {
      return { success: false, status: 400, message: 'Session security token expired. Please refresh the page and try again.' };
    }
    return { success: false, status: res.status, message: `Server returned status ${res.status}. Please try again.` };
  } catch (e) {
    return { success: false, message: 'Unable to reach the AutoCare server. Check that the server is running.' };
  }
}

async function fetchJSON(url, method = 'GET') {
  return api(url, null, method);
}

function toast(message, type = 'info') {
  let box = document.getElementById('acToastContainer');
  if (!box) {
    box = document.createElement('div');
    box.id = 'acToastContainer';
    box.className = 'ac-toast-container';
    document.body.appendChild(box);
  }
  const el = document.createElement('div');
  el.className = `ac-toast ${type}`;
  const icon = type === 'success' ? 'fa-check-circle text-success' : type === 'error' ? 'fa-exclamation-circle text-danger' : 'fa-info-circle text-primary';
  el.innerHTML = `<i class="fas ${icon}"></i><span>${esc(message)}</span>`;
  box.appendChild(el);
  setTimeout(() => el.remove(), 4500);
}

function showAlert(message, type = 'info') {
  toast(message, type);
  const el = document.getElementById('alertBox');
  if (!el) return;
  const cls = type === 'error' ? 'danger' : type === 'success' ? 'success' : 'info';
  el.innerHTML = `<div class="alert alert-${cls} py-2 px-3 mb-3">${esc(message)}</div>`;
}

/* ── Theme Management ── */
function initTheme() {
  const saved = localStorage.getItem('ac_theme') || 'light';
  document.documentElement.setAttribute('data-theme', saved);
  const ic = document.getElementById('themeIcon');
  if (ic) ic.className = saved === 'dark' ? 'fas fa-sun' : 'fas fa-moon';
}

function toggleTheme() {
  const cur = document.documentElement.getAttribute('data-theme') || 'light';
  const next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  localStorage.setItem('ac_theme', next);
  const ic = document.getElementById('themeIcon');
  if (ic) ic.className = next === 'dark' ? 'fas fa-sun' : 'fas fa-moon';
}

/* ── Location-First UX (Never Hardcodes Any City) ── */
function getSavedLocation() {
  try {
    const raw = sessionStorage.getItem('ac_service_location_google') || localStorage.getItem('ac_service_location');
    return raw ? JSON.parse(raw) : null;
  } catch (e) {
    return null;
  }
}

function setServiceLocation(locObj) {
  sessionStorage.removeItem('ac_service_location_google');
  if (locObj.source === 'google_geocode') {
    localStorage.removeItem('ac_service_location');
    sessionStorage.setItem('ac_service_location_google', JSON.stringify(locObj));
  } else {
    localStorage.setItem('ac_service_location', JSON.stringify(locObj));
  }
  updateLocationPill();
  window.dispatchEvent(new CustomEvent('ac:location-changed', { detail: locObj }));
}

function clearServiceLocation() {
  localStorage.removeItem('ac_service_location');
  sessionStorage.removeItem('ac_service_location_google');
  updateLocationPill();
  window.dispatchEvent(new CustomEvent('ac:location-changed', { detail: null }));
}

function updateLocationPill() {
  const pill = document.getElementById('navLocationLabel');
  if (!pill) return;
  const loc = getSavedLocation();
  if (!loc || !loc.label) {
    pill.textContent = 'Select Location';
    return;
  }
  const shortLabel = (loc.locality && loc.city)
    ? `${loc.locality}, ${loc.city}`
    : loc.label.split(',').slice(0, 2).join(',').trim();
  pill.textContent = shortLabel || loc.label;
}

function openLocationModal() {
  const el = document.getElementById('locationModal');
  if (el && window.bootstrap) {
    new bootstrap.Modal(el).show();
  }
}

function detectBrowserLocation() {
  const statusEl = document.getElementById('locDetectStatus');
  if (!navigator.geolocation) {
    if (statusEl) statusEl.innerHTML = '<div class="alert alert-warning py-2 small">Geolocation is not supported by your browser. Please enter your city or pincode manually.</div>';
    return;
  }
  if (statusEl) statusEl.innerHTML = '<div class="small text-primary"><i class="fas fa-spinner fa-spin me-1"></i>Requesting GPS location...</div>';
  navigator.geolocation.getCurrentPosition(
    async (pos) => {
      const { latitude, longitude, accuracy } = pos.coords;
      const rev = await fetchJSON(`/api/geocode/reverse?lat=${latitude}&lng=${longitude}`);
      const d = (rev && rev.data) ? rev.data : { label: `${latitude.toFixed(4)}, ${longitude.toFixed(4)}`, lat: latitude, lng: longitude };
      if (accuracy && accuracy > 3000 && statusEl) {
        statusEl.innerHTML = `<div class="alert alert-info py-2 small">Low GPS accuracy (~${Math.round(accuracy)}m). Detected: <strong>${esc(d.label)}</strong>. You can edit below if needed.</div>`;
      } else if (statusEl) {
        statusEl.innerHTML = `<div class="alert alert-success py-2 small">Location detected: <strong>${esc(d.label)}</strong></div>`;
      }
      setServiceLocation({ label: d.label, city: d.city || '', pincode: d.pincode || '', lat: latitude, lng: longitude, source: 'gps' });
      const modalEl = document.getElementById('locationModal');
      if (modalEl && window.bootstrap) {
        const inst = bootstrap.Modal.getInstance(modalEl);
        if (inst) setTimeout(() => inst.hide(), 700);

      }
    },
    (err) => {
      const msg = err.code === 1 ? 'Location permission denied. Please enter your city, area, or pincode manually.'
        : err.code === 3 ? 'Location request timed out. Please enter your location manually.'
        : 'GPS unavailable. Please enter your location manually.';
      if (statusEl) statusEl.innerHTML = `<div class="alert alert-warning py-2 small">${esc(msg)}</div>`;
    },
    { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 }
  );
}

async function applyManualLocation(e) {
  if (e) e.preventDefault();
  const txt = val('manualLocInput');
  if (!txt) return toast('Enter a city, locality, or pincode', 'error');
  const status = document.getElementById('locDetectStatus');
  if (status) status.textContent = 'Finding your address…';
  const result = await api('/api/geocode/address', { address: txt });
  if (!result.success) {
    setServiceLocation({label:txt,city:txt,lat:null,lng:null,source:'unresolved'});
    if(status){status.replaceChildren(document.createTextNode('Address not resolved. Old location cleared. Try a district, state or pincode, GPS, or ')); const a=document.createElement('a');a.href=googleSearchLink({label:txt});a.target='_blank';a.rel='noopener noreferrer';a.textContent='search Google Maps';status.append(a);}
    return toast('Location saved as search text only; coordinates not confirmed.', 'error');
  }
  setServiceLocation(result.data);
  toast(`Service location set to ${txt}`, 'success');
  const modalEl = document.getElementById('locationModal');
  if (modalEl && window.bootstrap) {
    const inst = bootstrap.Modal.getInstance(modalEl);
    if (inst) inst.hide();
  }

}

/* ── Notifications & Auth Nav ── */
function toggleNotifications() {
  const dd = document.getElementById('notifDropdown');
  if (!dd) return;
  dd.style.display = dd.style.display === 'block' ? 'none' : 'block';
  if(dd.style.display==='block') refreshNavCounts();
}

async function markAllNotificationsRead() {
  const res=await api("/api/notifications/read",{}); if(res.success) refreshNavCounts(); else toast(res.message,"error");
}
async function refreshNavCounts() {
  const [cRes, nRes] = await Promise.all([fetchJSON('/api/cart'), fetchJSON('/api/notifications')]);
  const cb = document.getElementById('cartBadge');
  if (cb && cRes.success) { cb.textContent = cRes.data?.count || 0; cb.style.display = cRes.data?.count ? 'inline-block' : 'none'; }
  const nb = document.getElementById('notifBadge');
  if (nb && nRes.success) { nb.textContent = nRes.unread_count; nb.style.display = nRes.unread_count ? 'inline-block' : 'none'; }
  const nBody = document.getElementById('notifDropdownBody');
  if (nBody && nRes.success) {
    nBody.innerHTML = (nRes.data || []).map(n => `<div class="p-2 border-bottom small ${n.is_read ? '' : 'bg-primary bg-opacity-10'}"><strong>${esc(n.title || 'Update')}</strong><div>${esc(n.message)}</div><button type="button" class="btn btn-sm btn-link p-0" data-notif-id="${Number(n.id)}">View / mark read</button></div>`).join('') || '<div class="p-3 small text-muted">No notifications</div>';
    nBody.querySelectorAll('[data-notif-id]').forEach(btn => btn.addEventListener('click', async () => {
      const n = nRes.data.find(item => item.id === Number(btn.dataset.notifId));
      const r = await api('/api/notifications/' + n.id + '/read', {});
      if (r.success && n.link_url && /^\/(?!\/)/.test(n.link_url)) location.href = n.link_url;
      else refreshNavCounts();
    }));
  }
}

async function initNav() {
  const res = await fetchJSON('/api/me');
  const nav = document.getElementById('mainNavLinks');
  const authBox = document.getElementById('navAuthBox');
  const bell = document.getElementById('navBellBtn');
  const role = res.logged_in && res.user ? res.user.role : 'guest';

  const links = role === 'mechanic' ? [
    { href: '/', label: 'Home' },
    { href: '/mechanic/dashboard', label: 'Workshop' },
    { href: '/nearby-mechanics', label: 'Garages' },
  ] : role === 'seller' ? [
    { href: '/', label: 'Home' },
    { href: '/seller/dashboard', label: 'Seller Hub' },
    { href: '/parts', label: 'Shop' },
  ] : role === 'customer' ? [
    { href: '/', label: 'Home' },
    { href: '/booking', label: 'Services' },
    { href: '/garage', label: 'My Garage' },
    { href: '/diagnostics', label: 'Diagnostics' },
    { href: '/parts', label: 'Shop' },
  ] : [
    { href: '/', label: 'Home' },
    { href: '/booking', label: 'Services' },
    { href: '/garage', label: 'My Garage' },
    { href: '/diagnostics', label: 'Diagnostics' },
    { href: '/parts', label: 'Shop' },
  ];

  if (nav) {
    nav.innerHTML = links.map(l => `<a href="${l.href}" class="${location.pathname === l.href ? 'active' : ''}">${l.label}</a>`).join('');
  }

  if (res.logged_in && res.user && authBox) {
    if (bell) bell.style.display = 'inline-flex';
    authBox.innerHTML = `
      <div class="dropdown">
        <button class="btn btn-sm btn-outline-light dropdown-toggle" data-bs-toggle="dropdown">${esc(res.user.name)}</button>
        <ul class="dropdown-menu dropdown-menu-end">
          <li><a class="dropdown-item" href="/dashboard">Dashboard</a></li>
          <li><a class="dropdown-item" href="/tracking">Track Service</a></li>
          <li><a class="dropdown-item" href="/orders">My Orders</a></li>
          <li><a class="dropdown-item" href="/account">Account Settings</a></li>
          <li><hr class="dropdown-divider"></li>
          <li><button class="dropdown-item text-danger" onclick="logoutUser()">Logout</button></li>
        </ul>
      </div>`;
    refreshNavCounts();
    setInterval(() => { if (!document.hidden) refreshNavCounts(); }, 15000);
  }
}

async function logoutUser() {
  await api('/api/logout', {}, 'POST');
  location.href = '/login';
}

document.addEventListener('DOMContentLoaded', () => {
  initTheme();
  initNav();
  updateLocationPill();
  if (window.lucide) window.lucide.createIcons();
  if (document.body.classList.contains('is-home')) {
    const hdr = document.querySelector('.ac-header');
    window.addEventListener('scroll', () => {
      if (hdr) hdr.classList.toggle('scrolled', window.scrollY > 30);
    });
  }
});


// Google Maps results are displayed separately from the OpenStreetMap map.
function safeExternalUrl(value) {
  try { const u = new URL(value); return ['https:', 'http:'].includes(u.protocol) ? u.href : ''; }
  catch (_) { return ''; }
}
function googleSearchLink(loc, kind = 'repair', query = '') {
  const term = (kind === 'parts' ? 'automotive spare parts shops' : kind === 'showroom' ? 'car dealerships and service centres' : kind === 'towing' ? 'vehicle towing service and tow truck' : 'car repair garages');
  const area = loc && loc.label ? ' near ' + loc.label : ' near me';
  return 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent((query + ' ' + term).trim() + area);
}
function externalBusinessCard(g, quoteIndex = null) {
  const phone = String(g.phone || '').replace(/[^+0-9]/g, '');
  const website = safeExternalUrl(g.website);
  const directions = safeExternalUrl(g.google_maps_url) || ('https://www.google.com/maps/dir/?api=1&destination=' + encodeURIComponent(g.lat + ',' + g.lng));
  const attrs = (g.attributions || []).map(a => {
    const uri = safeExternalUrl(a.providerUri);
    return uri ? `<a href="${esc(uri)}" target="_blank" rel="noopener noreferrer">${esc(a.provider || '')}</a>` : esc(a.provider || '');
  }).join(' · ');
  return `<article class="ac-card border rounded-3 my-2"><div class="d-flex justify-content-between align-items-start gap-2">
      <div><strong>${esc(g.name)}</strong><div class="small text-muted">${esc(g.address)}</div></div>
      ${g.rating_avg != null ? `<span class="badge bg-success">${Number(g.rating_avg).toFixed(1)} ★</span>` : '<span class="small text-muted">Rating unavailable</span>'}
    </div><div class="small text-muted my-2">${g.distance_km!=null && Number.isFinite(Number(g.distance_km)) ? Number(g.distance_km).toFixed(1)+' km straight-line' : 'Distance unavailable'}
    ${g.open_now === true ? ' · Open now' : g.open_now === false ? ' · Closed now' : ''}
    ${g.rating_count != null ? ' · ' + Number(g.rating_count) + ' ratings' : ''}</div>
    <p class="small fw-semibold mb-2">Price on request · External business</p>
    <div class="d-flex flex-wrap gap-2">
    ${phone.length >= 10 ? `<a class="btn btn-sm btn-primary" href="tel:${esc(phone)}">Call · ${esc(g.phone)}</a>` : '<span class="small text-muted">Phone not listed</span>'}
    ${website ? `<a class="btn btn-sm btn-outline-primary" href="${esc(website)}" target="_blank" rel="noopener noreferrer">Visit Website</a>` : ''}
    <a class="btn btn-sm btn-outline-secondary" href="${esc(directions)}" target="_blank" rel="noopener noreferrer">Open in Google Maps</a>
    ${quoteIndex !== null ? `<button type="button" class="btn btn-sm btn-outline-success" data-quote-index="${quoteIndex}">Add received price</button>` : ''}
    </div>${attrs ? `<div class="small text-muted mt-2">${attrs}</div>` : ''}</article>`;
}

function mapDirections(address){
  if(!address)return '';
  return '<a class="btn btn-sm btn-outline-primary my-2" target="_blank" rel="noopener noreferrer" href="https://www.google.com/maps/dir/?api=1&destination='+encodeURIComponent(address)+'">Google Maps directions</a>';
}
