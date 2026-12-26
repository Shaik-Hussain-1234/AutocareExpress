/* Account-scoped conversational assistant. All messages are inserted as text. */
(() => {
  const byId = id => document.getElementById(id);
  const launch = byId('acAssistantLaunch'), panel = byId('acAssistantPanel');
  if (!launch || !panel) return;
  const messages = byId('acAssistantMessages'), suggestions = byId('acAssistantSuggestions');
  const input = byId('acAssistantInput'), lang = byId('acAssistantLang'), vehicle = byId('acAssistantVehicle');
  const status = byId('acAssistantStatus'), send = byId('acAssistantSend');
  let initialized = false, pending = false, authenticated = false, serial = 0, awaitingLocation=null;
  const copy = {
    en: {welcome:'Hello! I’m AutoCare Assistant. Ask about your vehicle, nearby garages, repair prices, bookings or spare parts.', placeholder:'Ask about your vehicle…', prompts:['Find nearby garages','My next service','Compare repair prices','Track my order'], note:'General guidance, not a certified diagnosis.', wait:'Looking up your request…'},
    hi: {welcome:'नमस्ते! मैं AutoCare Assistant हूँ। अपने वाहन, नज़दीकी गैरेज, सर्विस बुकिंग या स्पेयर पार्ट्स के बारे में पूछें।', placeholder:'अपने वाहन के बारे में पूछें…', prompts:['नज़दीकी गैरेज','मेरी बुकिंग','सर्विस कीमत','ऑर्डर स्टेटस'], note:'सामान्य जानकारी, प्रमाणित निदान नहीं।', wait:'जानकारी खोज रहे हैं…'},
    te: {welcome:'నమస్కారం! నేను AutoCare Assistant. మీ వాహనం, సమీప గ్యారేజీలు, సర్వీస్ బుకింగ్ లేదా పార్ట్స్ గురించి అడగండి.', placeholder:'మీ వాహనం గురించి అడగండి…', prompts:['సమీప గ్యారేజీలు','నా బుకింగ్','సర్వీస్ ధర','ఆర్డర్ స్టేటస్'], note:'సాధారణ సమాచారం; నిర్ధారిత నిర్ధారణ కాదు.', wait:'మీ అభ్యర్థనను పరిశీలిస్తున్నాము…'}
  };
  const sourceLabels = {account_database:'Your account records',catalog_database:'AutoCare catalogue',safety:'Safety guidance',platform_navigation:'AutoCare navigation',local_knowledge:'Local knowledge',gemini_general:'Optional AI · general guidance',account_required:'Sign-in required',live_locations:'Live location results'};
  function safePath(url) { if(typeof url!=='string')return false; if(/^\/(?!\/)/.test(url) && !url.includes('\\'))return true; try{const u=new URL(url);return u.origin==='https://www.google.com' && u.pathname.startsWith('/maps/');}catch{return false;} }
  function addMessage(role, text, actions = [], source, createdAt) {
    const el = document.createElement('article');
    el.className = 'assistant-message assistant-' + role;
    const bubble = document.createElement('div'); bubble.className = 'assistant-bubble';
    bubble.textContent = String(text || '');
    el.append(bubble);
    const meta = document.createElement('div'); meta.className = 'assistant-message-meta';
    const parsed = createdAt ? new Date(createdAt) : new Date();
    const time = Number.isNaN(parsed.getTime()) ? '' : parsed.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'});
    meta.textContent = (sourceLabels[source] ? sourceLabels[source] + ' · ' : '') + time;
    el.append(meta);
    const links = actions.filter(a => safePath(a.url) && typeof a.label === 'string').slice(0,6);
    if (links.length) {
      const row = document.createElement('div'); row.className = 'assistant-action-row';
      links.forEach(a => { const link = document.createElement('a'); link.href = a.url; if(a.url.startsWith("https://")){link.target="_blank";link.rel="noopener noreferrer";} link.textContent = a.label; row.append(link); });
      el.append(row);
    }
    messages.append(el);
    messages.scrollTop = messages.scrollHeight;
    return el;
  }
  function updateLanguage() {
    const t = copy[lang.value] || copy.en;
    input.placeholder = t.placeholder; status.textContent = t.note;
    suggestions.replaceChildren();
    t.prompts.forEach(text => {
      const button = document.createElement('button'); button.className = 'assistant-suggestion'; button.type = 'button';
      button.textContent = text; button.onclick = () => { input.value = text; submitMessage(); };
      suggestions.append(button);
    });
  }
  function newChat() {
    serial++; awaitingLocation=null; messages.replaceChildren(); pending = false; send.disabled = false;
    suggestions.hidden = false; updateLanguage();
    addMessage('bot', (copy[lang.value] || copy.en).welcome);
  }
  async function init() {
    if (initialized) return;
    initialized = true;
    newChat();
    const me = await fetchJSON('/api/me');
    authenticated = !!(me.logged_in && me.user);
    byId('acAssistantHistory').hidden = !authenticated;
    byId('acAssistantClear').hidden = !authenticated;
    if (authenticated && me.user.role === 'customer') {
      const res = await fetchJSON('/api/vehicles');
      if (res.success && Array.isArray(res.data) && res.data.length) {
        res.data.forEach(v => { const opt = document.createElement('option'); opt.value = v.id; opt.textContent = v.brand + ' ' + v.model; vehicle.append(opt); });
        vehicle.hidden = false;
      }
    }
    // Server advertises configuration only, without exposing provider secrets.
    const capabilities = await fetchJSON('/api/assistant/capabilities');
    byId('acAssistantExternalRow').hidden = !(capabilities.success && capabilities.external_ai_available);
  }
  function openPanel() {
    launch.setAttribute('aria-expanded','true'); panel.hidden = false; launch.hidden = true;
    init(); input.focus();
  }
  function closePanel() {
    panel.hidden = true; launch.hidden = false; launch.setAttribute('aria-expanded','false'); launch.focus();
  }
  launch.addEventListener('click', openPanel);
  byId('acAssistantClose').onclick = closePanel;
  byId('acAssistantExpand').onclick = () => {
    const expanded = panel.classList.toggle('assistant-expanded');
    byId('acAssistantExpand').setAttribute('aria-label', expanded ? 'Reduce chat size' : 'Expand chat');
  };
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !panel.hidden) closePanel(); });
  window.openAutoCareAssistant = openPanel;
  byId('acAssistantNew').onclick = newChat;
  lang.onchange = () => { updateLanguage(); if (messages.children.length === 1) newChat(); };
  byId('acAssistantHistory').onclick = async () => {
    if (pending || !authenticated) return;
    const id = ++serial;
    const r = await fetchJSON('/api/assistant/history');
    if (id !== serial) return;
    if (!r.success) { status.textContent = r.message || 'Could not load history.'; return; }
    messages.replaceChildren();
    if (!(r.data || []).length) { newChat(); return; }
    r.data.forEach(entry => { addMessage('user',entry.message,[],null,entry.created_at); addMessage('bot',entry.reply,[],entry.source,entry.created_at); });
    suggestions.hidden = true;
  };
  byId('acAssistantClear').onclick = async () => {
    if (pending || !authenticated || !window.confirm('Permanently clear your saved assistant conversation history?')) return;
    const r = await api('/api/assistant/history', null,'DELETE');
    if (r.success) newChat(); else status.textContent = r.message || 'Could not clear history.';
  };
  async function submitMessage() {
    const message = input.value.trim();
    if (!message || pending) return;
    const requestSerial = serial;
    pending = true; send.disabled = true; input.value = '';
    suggestions.hidden = true;
    addMessage('user',message);
    const typing = addMessage('bot',(copy[lang.value] || copy.en).wait);
    typing.classList.add('assistant-typing');
    status.textContent = 'Sending…';
    const r = await api('/api/assistant/chat',{message, language:lang.value, vehicle_id:vehicle.value || null, external_ai:byId('acAssistantExternal').checked,location:typeof getSavedLocation==="function"?getSavedLocation():null,followup:awaitingLocation});
    if (requestSerial !== serial) return;
    typing.remove();
    if (r.success && r.data) {awaitingLocation=r.data.source==='platform_navigation' && r.data.search_kind?r.data.search_kind:null;if(r.data.language && lang.value!==r.data.language){lang.value=r.data.language;updateLanguage();} addMessage('bot',r.data.reply,r.data.actions || [],r.data.source);}
    else { addMessage('bot',r.message || 'The assistant is unavailable. Please try again.'); input.value = message; }
    pending = false; send.disabled = false; status.textContent = (copy[lang.value] || copy.en).note; input.focus();
  }
  byId('acAssistantForm').addEventListener('submit',e => {e.preventDefault();submitMessage();});
  input.addEventListener('keydown',e => {if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {e.preventDefault();submitMessage();}});
  // Voice input only when the browser offers speech recognition; text always works.
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (Speech) {
    const mic = byId('acAssistantVoice'); mic.hidden = false;
    mic.onclick = () => {
      if (pending) return;
      try {
        const rec = new Speech(); rec.lang = {en:'en-IN',hi:'hi-IN',te:'te-IN'}[lang.value]; rec.interimResults = false;
        mic.disabled = true; status.textContent = 'Speak now…';
        rec.onresult = ev => { input.value = ev.results[0][0].transcript; input.focus(); };
        rec.onerror = () => { status.textContent = 'Voice input unavailable; type your message.'; };
        rec.onend = () => { mic.disabled = false; };
        rec.start();
      } catch (_) { mic.disabled = false; status.textContent = 'Voice input unavailable; type your message.'; }
    };
  }
})();
