const API_BASE = 'http://localhost:8000';

/* ---------- Theme (dark by default, light optional) ---------- */
(function initTheme() {
  let saved = null;
  try { saved = localStorage.getItem('wavelength_theme'); } catch (e) {}
  document.documentElement.dataset.theme = saved === 'light' ? 'light' : 'dark';
})();

function toggleTheme() {
  const next = document.documentElement.dataset.theme === 'light' ? 'dark' : 'light';
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem('wavelength_theme', next); } catch (e) {}
}
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.theme-toggle').forEach((btn) => btn.addEventListener('click', toggleTheme));
});

/* ---------- Session token ---------- */
function getToken() { return localStorage.getItem('wavelength_token'); }
function setToken(token) { localStorage.setItem('wavelength_token', token); }
function clearToken() { localStorage.removeItem('wavelength_token'); }

function escapeHtml(str) {
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}

/* ---------- Errors ---------- */
// FastAPI sends `detail` as a string for HTTPException, or as a list of
// {msg, loc} objects for 422 validation errors. Turn either into readable text.
function errorMessage(detail, fallback = 'Something went wrong. Try again.') {
  if (!detail) return fallback;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (d.msg || '').replace(/^Value error,\s*/i, ''))
      .filter(Boolean)
      .map((m) => (/valid email/i.test(m) ? 'Enter a valid email address' : m))
      .join('. ') || fallback;
  }
  return fallback;
}

const NETWORK_ERROR = `Can't reach the server at ${API_BASE}. Make sure the backend is running (uvicorn main:app --reload).`;

async function apiFetch(path, options = {}) {
  try {
    return await fetch(`${API_BASE}${path}`, options);
  } catch (e) {
    throw new Error(NETWORK_ERROR);
  }
}

// Wrapper around fetch() that attaches the Bearer token and redirects
// to login on a 401 (expired/missing session).
async function authFetch(path, options = {}) {
  const token = getToken();
  const headers = { ...(options.body instanceof FormData ? {} : {'Content-Type': 'application/json'}), ...(options.headers || {}) };
  if (token) headers['Authorization'] = `Bearer ${token}`;

  const res = await apiFetch(path, { ...options, headers });

  if (res.status === 401) {
    clearToken();
    window.location.href = 'login.html';
    throw new Error('Session expired');
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(errorMessage(err.detail, `Server responded ${res.status}`));
  }
  return res.json();
}

function requireAuth() {
  if (!getToken()) window.location.href = 'login.html';
}

/* ---------- Validators (mirror the rules in backend/models.py) ---------- */
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
function isValidEmail(email) { return EMAIL_RE.test(email.trim()); }

const EMAIL_TYPOS = {
  'gmial.com': 'gmail.com', 'gmai.com': 'gmail.com', 'gmail.co': 'gmail.com', 'gamil.com': 'gmail.com',
  'gmail.con': 'gmail.com', 'hotmial.com': 'hotmail.com', 'hotmail.con': 'hotmail.com',
  'yaho.com': 'yahoo.com', 'yahoo.con': 'yahoo.com', 'outlok.com': 'outlook.com', 'outlook.con': 'outlook.com',
  'icloud.con': 'icloud.com',
};
function emailTypoFix(email) {
  const [local, domain] = email.trim().toLowerCase().split('@');
  if (!domain || !EMAIL_TYPOS[domain]) return null;
  return `${local}@${EMAIL_TYPOS[domain]}`;
}

function passwordChecks(pw) {
  return {
    length: pw.length >= 8,
    letter: /[A-Za-z]/.test(pw),
    number: /\d/.test(pw),
    // bcrypt only uses the first 72 bytes
    notTooLong: new TextEncoder().encode(pw).length <= 72,
  };
}
function passwordScore(pw) {
  const c = passwordChecks(pw);
  if (!pw) return 0;
  let s = 0;
  if (c.length) s++;
  if (c.letter && c.number) s++;
  if (pw.length >= 12) s++;
  if (/[^A-Za-z0-9]/.test(pw) && /[A-Z]/.test(pw)) s++;
  return Math.max(s, 1);
}

/* Small Markdown renderer: escape source HTML first; links remain plain text. */
function renderMarkdown(raw) {
  function inline(text) {
    return escapeHtml(text)
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*\*([^*]+)\*\*\*/g, '<strong><em>$1</em></strong>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/__([^_]+)__/g, '<strong>$1</strong>')
      .replace(/\*([^*\n]+)\*/g, '<em>$1</em>')
      .replace(/(^|\s)_([^_\n]+)_(?=\s|$|[.,!?])/g, '$1<em>$2</em>');
  }
  let list = null;
  let html = '';
  for (const line of String(raw || '').split(/\r?\n/)) {
    const bullet = line.match(/^\s*[-*+]\s+(.+)$/);
    const ordered = line.match(/^\s*\d+[.)]\s+(.+)$/);
    const type = bullet ? 'ul' : ordered ? 'ol' : null;
    if (list && list !== type) { html += `</${list}>`; list = null; }
    if (type) {
      if (!list) { html += `<${type}>`; list = type; }
      html += `<li>${inline((bullet || ordered)[1])}</li>`;
    } else if (/^#{1,6}\s/.test(line)) {
      html += `<p><strong>${inline(line.replace(/^#{1,6}\s+/, ''))}</strong></p>`;
    } else {
      html += line.trim() ? `<div>${inline(line)}</div>` : '<br>';
    }
  }
  if (list) html += `</${list}>`;
  return html;
}

async function copyContent(button, contentElement) {
  const iconOnly = button.classList.contains('draft-copy-btn');
  const originalIcon = button.innerHTML;
  const originalLabel = button.getAttribute('aria-label');
  const text = contentElement.innerText.trim();
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const field = document.createElement('textarea');
      field.value = text;
      field.style.position = 'fixed';
      field.style.opacity = '0';
      document.body.appendChild(field);
      try {
        field.select();
        if (!document.execCommand('copy')) throw new Error('Copy unavailable');
      } finally { field.remove(); button.focus(); }
    }
    button.textContent = iconOnly ? '✓' : 'Copied!';
    if (iconOnly) { button.title = 'Copied!'; button.setAttribute('aria-label', 'Draft copied'); }
    logClientActivity('draft_copied',{asset_kind:'draft'});
  } catch (err) {
    button.textContent = iconOnly ? '!' : 'Select text to copy';
    if (iconOnly) { button.title = 'Select text to copy'; button.setAttribute('aria-label', 'Copy failed; select text to copy'); }
  }
  setTimeout(() => {
    if (iconOnly) { button.innerHTML = originalIcon; button.title = 'Copy draft'; button.setAttribute('aria-label', originalLabel); }
    else button.textContent = 'Copy';
  }, 2500);
}

function downloadCampaignPoster(image, content, brand) {
  const canvas=document.createElement('canvas');const ctx=canvas.getContext('2d');
  canvas.width=1080;ctx.font='30px sans-serif';
  const lines=[];
  for (const paragraph of content.split(/\n/)) {
    let line='';
    for(const word of paragraph.split(/\s+/)) {
      if(ctx.measureText(line + word).width > 940 && line){lines.push(line);line='';}
      // Split unusually long tokens so URLs cannot overflow the poster.
      for(const char of word){if(ctx.measureText(line+char).width>940){lines.push(line);line='';}line+=char;}
      line+=' ';
    }
    lines.push(line.trimEnd());
  }
  canvas.height=1080+180+lines.length*42;
  ctx.fillStyle='#171232';ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.drawImage(image,0,0,1080,1080);
  ctx.fillStyle='#cbb7ff';ctx.font='bold 28px sans-serif';ctx.fillText(brand,70,1140,940);
  ctx.fillStyle='#ffffff';ctx.font='30px sans-serif';
  lines.forEach((line,i)=>ctx.fillText(line,70,1200+i*42));
  const a=document.createElement('a');a.download='campaign-poster.png';a.href=canvas.toDataURL('image/png');a.click();logClientActivity('poster_downloaded',{asset_kind:'poster'});
}


function readLogoFile(file) {
  return new Promise((resolve, reject) => {
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 1_000_000) {
      reject(new Error('Choose a PNG, JPEG or WebP image under 1 MB.')); return;
    }
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('Could not read the image.'));
    reader.readAsDataURL(file);
  });
}


async function downloadProjectDocument(projectId, documentId, name) {
  const response=await apiFetch(`/projects/${encodeURIComponent(projectId)}/documents/${encodeURIComponent(documentId)}/download`,{headers:{Authorization:`Bearer ${getToken()}`}});
  if(response.status===401){clearToken();location.href='login.html';throw new Error('Session expired');}
  if(!response.ok){const error=await response.json().catch(()=>({}));throw new Error(errorMessage(error.detail,'Could not download the PDF.'));}
  logClientActivity('document_downloaded',{project_id:projectId,asset_kind:'document'});
  const url=URL.createObjectURL(await response.blob());
  const link=document.createElement('a');link.href=url;link.download=name;link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

async function previewProjectDocument(projectId, documentId) {
  const doc=await authFetch(`/projects/${encodeURIComponent(projectId)}/documents/${encodeURIComponent(documentId)}`);
  let dialog=document.getElementById('document-preview');
  if(!dialog){
    dialog=document.createElement('dialog');dialog.id='document-preview';dialog.className='project-dialog document-preview';
    const close=document.createElement('button');close.className='btn-ghost';close.textContent='Close';close.type='button';close.onclick=()=>dialog.close();
    const title=document.createElement('h2');title.className='document-title';
    const warnings=document.createElement('p');warnings.className='document-warnings';
    const text=document.createElement('pre');text.className='document-text';
    dialog.append(close,title,warnings,text);document.body.appendChild(dialog);
  }
  dialog.querySelector('.document-title').textContent=doc.name;
  dialog.querySelector('.document-warnings').textContent=(doc.warnings || []).join(' ');
  dialog.querySelector('.document-text').textContent=doc.pages.map(page=>`Page ${page.page} · ${page.method==='ocr' ? 'OCR' : 'Embedded text'}${page.warning ? ' · '+page.warning : ''}\n\n${page.text || '(No readable text)'} `).join('\n\n────────────\n\n');
  dialog.showModal();
}


function logClientActivity(event, metadata = {}) {
  const token=getToken();if(!token)return;
  const projectId=metadata.project_id || new URLSearchParams(location.search).get('project') || undefined;
  const body={event,project_id:projectId};
  if(metadata.state)body.state=metadata.state;
  if(metadata.asset_kind)body.asset_kind=metadata.asset_kind;
  // Best effort: analytics cannot block work or recursively report its own failures.
  apiFetch('/activity',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json',Authorization:`Bearer ${token}`},body:JSON.stringify(body)}).catch(()=>{});
}
