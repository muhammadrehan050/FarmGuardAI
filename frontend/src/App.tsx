import LocationMapV2 from "./LocationMapV2";
import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Beef,
  Brain,
  CheckCircle2,
  ClipboardList,
  FileCheck2,
  ExternalLink,
  Download,
  LayoutDashboard,
  LogOut,
  MapPin,
  Navigation,
  Settings2,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Users,
} from 'lucide-react';
import { api, currentUser, downloadApiFile, logout, SessionUser, setSession, setStoredUser, token } from './api';

type Animal = {
  _id: string;
  name: string;
  tag_number: string;
  species: string;
  breed: string;
  gender: string;
  status: string;
  weight?: number;
};

type PageName =
  | 'Dashboard'
  | 'Animals'
  | 'AI Health'
  | 'Image Analysis'
  | 'Alerts'
  | 'Vet Cases'
  | 'Reports'
  | 'Verified Labels'
  | 'Users'
  | 'AI Models'
  | 'All Cases'
  | 'Location & Vets'
  | 'Service Area'
  | 'Geo Oversight';

const FARMER_NAV: [PageName, any][] = [
  ['Dashboard', LayoutDashboard],
  ['Animals', Beef],
  ['AI Health', Brain],
  ['Image Analysis', Sparkles],
  ['Alerts', AlertTriangle],
  ['Vet Cases', Stethoscope],
  ['Location & Vets', MapPin],
  ['Reports', ClipboardList],
];
const VET_NAV: [PageName, any][] = [
  ['Dashboard', LayoutDashboard],
  ['Vet Cases', Stethoscope],
  ['Verified Labels', FileCheck2],
  ['Service Area', Navigation],
];
const ADMIN_NAV: [PageName, any][] = [
  ['Dashboard', LayoutDashboard],
  ['Users', Users],
  ['AI Models', Brain],
  ['All Cases', Stethoscope],
  ['Geo Oversight', MapPin],
];

const CATTLE_BREEDS = ['Sahiwal', 'Holstein Friesian', 'Jersey', 'Red Sindhi', 'Crossbreed'];
const BUFFALO_BREEDS = ['Nili-Ravi', 'Kundi', 'Azakheli'];

function Auth({ done }: { done: (user: SessionUser) => void }) {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<'farmer' | 'veterinarian'>('farmer');
  const [err, setErr] = useState('');
  const [info, setInfo] = useState('');

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setErr('');
    setInfo('');
    try {
      const payload: any = { email, password };
      if (mode === 'register') {
        payload.name = name;
        payload.role = role;
      }
      const data = await api(`/auth/${mode}`, { method: 'POST', body: JSON.stringify(payload) });
      if (data.requires_approval) {
        setInfo(data.message || 'Account is awaiting administrator approval.');
        setMode('login');
        return;
      }
      setSession(data.access_token, data.user);
      done(data.user);
    } catch (e: any) {
      setErr(e.message);
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-card">
        <div className="brand big"><div className="logo">FG</div><div>FarmGuardAI</div></div>
        <h1>{mode === 'login' ? 'Welcome back' : 'Create your account'}</h1>
        <p>AI-assisted cattle and buffalo health monitoring.</p>
        <form onSubmit={submit}>
          {mode === 'register' && <input placeholder="Full name" value={name} onChange={e => setName(e.target.value)} required />}
          {mode === 'register' && (
            <select value={role} onChange={e => setRole(e.target.value as any)}>
              <option value="farmer">Farmer</option>
              <option value="veterinarian">Veterinarian</option>
            </select>
          )}
          <input type="email" placeholder="Email" value={email} onChange={e => setEmail(e.target.value)} required />
          <input type="password" placeholder="Password (8+ characters)" value={password} onChange={e => setPassword(e.target.value)} required />
          {err && <div className="error">{err}</div>}
          {info && <div className="info">{info}</div>}
          <button className="primary">{mode === 'login' ? 'Sign in' : 'Create account'}</button>
        </form>
        <button className="link" onClick={() => setMode(mode === 'login' ? 'register' : 'login')}>
          {mode === 'login' ? 'Create an account' : 'Already have an account? Sign in'}
        </button>
      </div>
    </div>
  );
}

export default function App() {
  const [user, setUser] = useState<SessionUser | null>(token() ? currentUser() : null);
  const [page, setPage] = useState<PageName>('Dashboard');
  const [dash, setDash] = useState<any>(null);
  const [animals, setAnimals] = useState<Animal[]>([]);
  const [alerts, setAlerts] = useState<any[]>([]);
  const [notice, setNotice] = useState('');

  const nav = user?.role === 'admin' ? ADMIN_NAV : user?.role === 'veterinarian' ? VET_NAV : FARMER_NAV;

  async function refresh() {
    if (!token()) return;
    try {
      const me = await api('/auth/me');
      setStoredUser(me);
      setUser(me);
      setDash(await api('/dashboard'));
      if (me.role === 'farmer') {
        setAnimals(await api('/animals'));
        setAlerts(await api('/alerts'));
      }
    } catch (e: any) {
      setNotice(e.message);
    }
  }

  useEffect(() => {
    const handler = (e: any) => {
      setUser(null);
      setNotice(e.detail || 'Your session expired. Please sign in again.');
    };
    window.addEventListener('fg:auth-expired', handler);
    if (token()) refresh();
    return () => window.removeEventListener('fg:auth-expired', handler);
  }, []);

  useEffect(() => {
    if (user && !nav.some(([name]) => name === page)) setPage('Dashboard');
  }, [user?.role]);

  if (!user || !token()) return <Auth done={u => { setUser(u); setPage('Dashboard'); setTimeout(refresh, 0); }} />;

  return (
    <div className="app">
      <aside>
        <div className="brand"><div className="logo">FG</div><div>FarmGuardAI</div></div>
        <div className="role-chip">{user.role.replace('_', ' ')}</div>
        <div className="navlabel">WORKSPACE</div>
        {nav.map(([name, Icon]) => (
          <button key={name} className={page === name ? 'nav active' : 'nav'} onClick={() => { setPage(name); setNotice(''); }}>
            <Icon size={19} />{name}
          </button>
        ))}
        <div className="aside-bottom">
          <div className="safe"><ShieldCheck size={17} /> Decision-support system</div>
          <button className="nav" onClick={() => { logout(); setUser(null); }}><LogOut size={19} />Logout</button>
        </div>
      </aside>
      <main>
        <header>
          <div><h1>{page}</h1><p>{subtitleFor(user.role)}</p></div>
          <div className="avatar" title={`${user.name} · ${user.role}`}>{user.name?.[0]?.toUpperCase() || 'F'}</div>
        </header>
        {notice && <div className="notice"><span>{notice}</span><button onClick={() => setNotice('')}>×</button></div>}

        {page === 'Dashboard' && <Dashboard d={dash} user={user} animals={animals} />}
        {user.role === 'farmer' && page === 'Animals' && <Animals animals={animals} refresh={refresh} />}
        {user.role === 'farmer' && page === 'AI Health' && <Prediction animals={animals} refresh={refresh} setNotice={setNotice} />}
        {user.role === 'farmer' && page === 'Image Analysis' && <ImageAI animals={animals} refresh={refresh} setNotice={setNotice} />}
        {user.role === 'farmer' && page === 'Alerts' && <Alerts data={alerts} refresh={refresh} />}
        {user.role === 'farmer' && page === 'Vet Cases' && <FarmerCases />}
        {user.role === 'farmer' && page === 'Location & Vets' && <FarmerLocation refresh={refresh} />}
        {user.role === 'farmer' && page === 'Reports' && <Reports />}
        {user.role === 'veterinarian' && page === 'Vet Cases' && <VetCases />}
        {user.role === 'veterinarian' && page === 'Verified Labels' && <VerifiedLabels />}
        {user.role === 'veterinarian' && page === 'Service Area' && <VetServiceArea refresh={refresh} />}
        {user.role === 'admin' && page === 'Users' && <AdminUsers />}
        {user.role === 'admin' && page === 'AI Models' && <AdminModels />}
        {user.role === 'admin' && page === 'All Cases' && <AdminCases />}
        {user.role === 'admin' && page === 'Geo Oversight' && <AdminGeoOversight refresh={refresh} />}
      </main>
    </div>
  );
}

function subtitleFor(role: SessionUser['role']) {
  if (role === 'veterinarian') return 'Review AI-flagged cattle and buffalo cases and verify outcomes.';
  if (role === 'admin') return 'Manage users, model readiness, verification flow and system oversight.';
  return 'Monitor cattle and buffalo health, records and AI screening results.';
}

function Dashboard({ d, user, animals }: { d: any; user: SessionUser; animals: Animal[] }) {
  if (user.role === 'veterinarian') {
    const cards = [
      ['Available cases', d?.available_cases || 0, Stethoscope],
      ['Assigned cases', d?.assigned_cases || 0, ClipboardList],
      ['Verified reviews', d?.verified_reviews || 0, CheckCircle2],
      ['Service location', d?.geo?.location_configured ? 'Ready' : 'Missing', MapPin],
    ];
    return <DashboardCards cards={cards} title="Veterinary review workspace" copy="Prioritize AI-flagged cases, verify labels and return recommendations to farmers." />;
  }
  if (user.role === 'admin') {
    const cards = [
      ['Users', d?.users || 0, Users],
      ['Pending vets', d?.pending_vets || 0, Stethoscope],
      ['Open cases', d?.open_cases || 0, AlertTriangle],
      ['Active alerts', d?.active_alerts || 0, Activity],
      ['Geo events', d?.geo?.verified_disease_events || 0, MapPin],
    ];
    return <><DashboardCards cards={cards} title="System oversight" copy="Keep roles, AI readiness and veterinary verification visible from one place." /><Panel title="Model readiness"><ModelStatus m={d?.models} /></Panel></>;
  }

  const cards = [
    ['Total animals', d?.total_animals || 0, Beef],
    ['Active alerts', d?.active_alerts || 0, AlertTriangle],
    ['High-risk alerts', d?.high_risk_alerts || 0, Activity],
    ['Open vet cases', d?.open_vet_cases || 0, Stethoscope],
    ['Nearby vets', d?.geo?.nearby_vets || 0, Navigation],
  ];
  return <>
    <DashboardCards cards={cards} title="Keep every cow and buffalo visible, traceable and monitored." copy="FarmGuardAI combines multi-indicator health screening, image AI, alerts and veterinary verification." />
    <div className="grid2">
      <Panel title="Recent animals"><div className="table">{animals.slice(0, 5).map(a => <div className="tr" key={a._id}><div><b>{a.name}</b><small>{a.tag_number} · {a.species} · {a.breed}</small></div><span className="pill green">{a.status}</span></div>)}{!animals.length && <Empty text="Add your first animal to begin." />}</div></Panel>
      <Panel title="Model readiness"><ModelStatus m={d?.models} /></Panel>
    </div>
  </>;
}

function DashboardCards({ cards, title, copy }: { cards: any[]; title: string; copy: string }) {
  return <><section className="hero"><div><span className="eyebrow">FARMGUARD AI</span><h2>{title}</h2><p>{copy}</p></div><div className="hero-orb"><Brain size={42} /></div></section><div className="cards">{cards.map(([t, v, Icon]: any) => <div className="card" key={t}><div className="icon"><Icon size={21} /></div><div><div className="metric">{v}</div><div className="muted">{t}</div></div></div>)}</div></>;
}

function ModelStatus({ m }: { m: any }) {
  return <div className="model-list">
    <ModelRow name="Stage-1 Random Forest health screen" ready={m?.tabular?.ready} source={m?.tabular?.metadata?.source} />
    <ModelRow name="Stage-2 verified disease model" ready={m?.tabular?.stage2?.ready} source={m?.tabular?.stage2?.reason || m?.tabular?.stage2?.metadata?.source} />
    <ModelRow name="MobileNetV2 image model" ready={m?.vision?.ready} source={m?.vision?.metadata?.source} />
    <div className="disclaimer">All AI outputs are decision-support only and do not replace a veterinarian.</div>
  </div>;
}
function ModelRow({ name, ready, source }: { name: string; ready: boolean; source?: string }) {
  return <div className="model-row"><div><b>{name}</b><small>{source || 'No trained model metadata'}</small></div><span className={'pill ' + (ready ? 'green' : 'amber')}>{ready ? 'Ready' : 'Gated / unavailable'}</span></div>;
}
function Panel({ title, children }: { title: string; children: React.ReactNode }) { return <section className="panel"><div className="panel-title"><h3>{title}</h3></div>{children}</section>; }
function Empty({ text }: { text: string }) { return <div className="empty">{text}</div>; }

function Animals({ animals, refresh }: { animals: Animal[]; refresh: () => void }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const filtered = animals.filter(a => (a.name + a.tag_number + a.breed + a.species).toLowerCase().includes(q.toLowerCase()));
  return <>
    <div className="toolbar"><div className="search"><Search size={18} /><input placeholder="Search animal, tag or breed" value={q} onChange={e => setQ(e.target.value)} /></div><button className="primary small" onClick={() => setOpen(true)}><Plus size={18} /> Add animal</button></div>
    <Panel title="Livestock directory"><div className="animal-grid">{filtered.map(a => <div className="animal-card" key={a._id}><div className="cow-icon"><Beef /></div><div><h3>{a.name}</h3><p>{a.tag_number} · {a.species} · {a.breed}</p><div className="animal-meta"><span>{a.gender}</span><span>{a.weight ? `${a.weight} kg` : 'Weight not set'}</span></div></div><span className="pill green">{a.status}</span></div>)}</div>{!filtered.length && <Empty text="No animals found." />}</Panel>
    {open && <AnimalModal close={() => setOpen(false)} done={() => { setOpen(false); refresh(); }} />}
  </>;
}

function AnimalModal({ close, done }: { close: () => void; done: () => void }) {
  const [f, setF] = useState<any>({ species: 'Cattle', breed: 'Sahiwal', gender: 'Female', status: 'Active' });
  const [err, setErr] = useState('');
  const breeds = f.species === 'Buffalo' ? BUFFALO_BREEDS : CATTLE_BREEDS;
  async function save(e: React.FormEvent) {
    e.preventDefault();
    try { await api('/animals', { method: 'POST', body: JSON.stringify(f) }); done(); }
    catch (e: any) { setErr(e.message); }
  }
  return <div className="modal"><form className="modal-card" onSubmit={save}><h2>Add animal</h2><div className="form-grid">
    <input placeholder="Animal name" required onChange={e => setF({ ...f, name: e.target.value })} />
    <input placeholder="Tag number" required onChange={e => setF({ ...f, tag_number: e.target.value })} />
    <select value={f.species} onChange={e => { const species = e.target.value; setF({ ...f, species, breed: species === 'Buffalo' ? BUFFALO_BREEDS[0] : CATTLE_BREEDS[0] }); }}><option>Cattle</option><option>Buffalo</option></select>
    <select value={f.breed} onChange={e => setF({ ...f, breed: e.target.value })}>{breeds.map(b => <option key={b}>{b}</option>)}</select>
    <select value={f.gender} onChange={e => setF({ ...f, gender: e.target.value })}><option>Female</option><option>Male</option></select>
    <input type="number" min="0" placeholder="Weight kg" onChange={e => setF({ ...f, weight: Number(e.target.value) })} />
  </div>{err && <div className="error">{err}</div>}<div className="modal-actions"><button type="button" className="secondary" onClick={close}>Cancel</button><button className="primary">Save animal</button></div></form></div>;
}

const HEALTH_DEFAULTS: any = {
  Age: 3,
  Temperature: 38.6,
  Heart_Rate: 65,
  Respiration_Rate: 22,
  Appetite: 'normal',
  Activity: 'normal',
  Milk_Yield_Change: 'normal',
  Water_Intake: 'normal',
  Weight_Change: 'stable',
  Body_Condition: 'normal',
  Rumination: 'normal',
};

function Prediction({ animals, refresh, setNotice }: { animals: Animal[]; refresh: () => void; setNotice: (x: string) => void }) {
  const [id, setId] = useState(animals[0]?._id || '');
  const [f, setF] = useState<any>(HEALTH_DEFAULTS);
  const [result, setResult] = useState<any>(null);
  const animal = animals.find(a => a._id === id);
  async function run(e: React.FormEvent) {
    e.preventDefault();
    try {
      setNotice('');
      const r = await api(`/animals/${id}/predict-health`, { method: 'POST', body: JSON.stringify(f) });
      setResult(r); refresh();
    } catch (e: any) { setNotice(e.message); }
  }
  return <div className="grid2 ai-grid"><Panel title="Stage-1 multi-indicator health screening"><form onSubmit={run}>
    <label>Animal</label><select value={id} onChange={e => { setId(e.target.value); setResult(null); }} required><option value="">Select animal</option>{animals.map(a => <option key={a._id} value={a._id}>{a.name} · {a.tag_number} · {a.species}</option>)}</select>
    {animal && <div className="ai-context"><b>{animal.species}</b><span>Species is locked to the registered animal profile.</span></div>}
    <div className="form-grid"><NumberField name="Age" label="Age (years)" f={f} setF={setF} /><NumberField name="Temperature" label="Body temperature °C" f={f} setF={setF} /><NumberField name="Heart_Rate" label="Heart rate / min" f={f} setF={setF} /><NumberField name="Respiration_Rate" label="Respiration / min" f={f} setF={setF} /></div>
    <div className="form-grid">
      <SelectField name="Appetite" label="Appetite" options={['normal', 'reduced', 'none']} f={f} setF={setF} />
      <SelectField name="Activity" label="Activity" options={['normal', 'reduced', 'lethargic']} f={f} setF={setF} />
      <SelectField name="Milk_Yield_Change" label="Milk yield change" options={['not_applicable', 'normal', 'slight_drop', 'major_drop']} f={f} setF={setF} />
      <SelectField name="Water_Intake" label="Water intake" options={['normal', 'reduced', 'increased']} f={f} setF={setF} />
      <SelectField name="Weight_Change" label="Weight change" options={['stable', 'loss', 'gain']} f={f} setF={setF} />
      <SelectField name="Body_Condition" label="Body condition" options={['normal', 'thin', 'very_thin', 'overweight']} f={f} setF={setF} />
      <SelectField name="Rumination" label="Rumination" options={['normal', 'reduced', 'absent']} f={f} setF={setF} />
    </div>
    <div className="model-scope"><b>Committee-safe Stage 1</b><span>Output is only Healthy vs Potentially Unhealthy.</span><small>A single mild feeding/activity change is not enough by itself. Stage 2 remains gated until verified non-synthetic disease labels are installed.</small></div>
    <button className="primary" disabled={!id}><Brain size={18} /> Run health screening</button>
  </form></Panel><Panel title="AI screening result">{result ? <ResultCard r={result} /> : <Empty text="Run a multi-indicator assessment to see health risk, confidence and review guidance." />}</Panel></div>;
}

function NumberField({ name, label, f, setF }: any) { return <div><label>{label}</label><input type="number" step="any" value={f[name]} onChange={e => setF({ ...f, [name]: Number(e.target.value) })} required /></div>; }
function SelectField({ name, label, options, f, setF }: any) { return <div><label>{label}</label><select value={f[name]} onChange={e => setF({ ...f, [name]: e.target.value })}>{options.map((o: string) => <option key={o} value={o}>{o.replaceAll('_', ' ')}</option>)}</select></div>; }

function ResultCard({ r }: { r: any }) {
  const probs = Object.entries(r.probabilities || {}).sort((a: any, b: any) => b[1] - a[1]);
  const displayPrediction = String(r.prediction || '').replaceAll('_', ' ');
  return <div className="result">
    <div className="riskline"><span className={'risk ' + String(r.risk_level || 'LOW').toLowerCase()}>{r.risk_level || 'LOW'}</span><span>Risk flag</span><span className={'confidence-pill ' + String(r.confidence_band || 'LOW').toLowerCase()}>{r.confidence_band || 'LOW'} confidence</span></div>
    <h2>{displayPrediction}</h2>
    {r.prediction === 'Review Required' && <div className="review-callout">Top model class: <b>{r.raw_prediction}</b>. Result is intentionally held for review.</div>}
    <div className="confidence"><span style={{ width: `${Math.round((r.confidence || 0) * 100)}%` }} /></div><b>{Math.round((r.confidence || 0) * 1000) / 10}% model confidence</b>
    {probs.length > 0 && <div className="probabilities"><h4>{r.screening_type === 'stage1_health' ? 'Health screening probabilities' : 'Model probability distribution'}</h4>{probs.map(([label, p]: any) => <div className="prob-row" key={label}><span>{String(label).replaceAll('_', ' ')}</span><div><i style={{ width: `${Math.round(p * 100)}%` }} /></div><b>{Math.round(p * 1000) / 10}%</b></div>)}</div>}
    {(r.indicator_flags?.length > 0 || r.severe_flags?.length > 0) && <div className="explain-box"><b>Indicators considered</b>{[...(r.severe_flags || []), ...(r.indicator_flags || [])].map((x: string) => <span key={x}>{x.replaceAll('_', ' ')}</span>)}</div>}
    {r.image_quality && <div className="quality-box"><b>Image quality</b><span>{r.image_quality.acceptable ? 'Acceptable for screening' : 'Review recommended'} · {r.image_quality.width}×{r.image_quality.height}</span>{r.image_quality.issues?.length > 0 && <small>{r.image_quality.issues.join(', ').replaceAll('_', ' ')}</small>}</div>}
    {r.review_reasons?.length > 0 && <div className="dataset-warning">Review required: {r.review_reasons.join(', ').replaceAll('_', ' ')}</div>}
    {r.stage2 && <div className="stage2-box"><b>Stage 2 disease prediction</b><span>{r.stage2.enabled ? `${r.stage2.prediction} (${Math.round(r.stage2.confidence * 1000) / 10}%)` : r.stage2.reason}</span></div>}
    <div className="result-meta"><div><small>Selected model</small><b>{r.model_name}</b></div><div><small>Version</small><b>{r.model_version}</b></div><div><small>Training source</small><b>{r.model_source}</b></div></div>
    {r.dataset_is_synthetic && <div className="dataset-warning">Stage-1 training data is an engineering/FYP bootstrap dataset. The architecture is complete, but clinical claims require verified real-world labels.</div>}
    <div className="disclaimer">AI-assisted screening only. All treatment and final diagnosis decisions require qualified veterinary examination.</div>
  </div>;
}

function ImageAI({ animals, refresh, setNotice }: { animals: Animal[]; refresh: () => void; setNotice: (x: string) => void }) {
  const [id, setId] = useState(animals[0]?._id || '');
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const [preview, setPreview] = useState('');
  useEffect(() => {
    if (!file) { setPreview(''); return; }
    const url = URL.createObjectURL(file); setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  async function run(e: React.FormEvent) {
    e.preventDefault(); if (!file || !id || inFlight.current) return;
    inFlight.current = true; setBusy(true); setResult(null); setNotice('');
    const fd = new FormData(); fd.append('image', file);
    try { const r = await api(`/animals/${id}/analyze-image`, { method: 'POST', body: fd }); setResult(r); refresh(); }
    catch (e: any) { setResult(null); setNotice(e.message); }
    finally { inFlight.current = false; setBusy(false); }
  }
  const cam = result?.gradcam;
  const guard = result?.image_guard;
  const safeImage = (v: unknown): v is string => typeof v === 'string' && /^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(v);
  return <div className="grid2"><Panel title="MobileNetV2 image analysis"><form onSubmit={run}>
    <label>Animal</label><select value={id} disabled={busy} onChange={e => { setId(e.target.value); setResult(null); setNotice(''); }} required><option value="">Select animal</option>{animals.map(a => <option key={a._id} value={a._id}>{a.name} · {a.tag_number} · {a.species}</option>)}</select>
    <div className="drop"><Sparkles size={28} /><b>Upload cattle or buffalo image</b><span>JPG, PNG or WEBP · image quality and uncertainty checks are applied</span><input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={e => { setFile(e.target.files?.[0] || null); setResult(null); setNotice(''); }} />{preview && <img src={preview} alt="Selected image" style={{ maxWidth: '100%', maxHeight: 240, objectFit: 'contain', borderRadius: 8 }} />}</div>
    <button className="primary" disabled={busy || !id || !file}>{busy ? 'Analyzing image…' : 'Analyze image'}</button></form></Panel>
    <Panel title="Visual screening result">{result ? <><ResultCard r={result} />
    {result.duplicate_reused && <div className="quality-box"><b>Previously analyzed image</b><small>Existing screening record reused. No duplicate alert or veterinary case was created; missing linked records may be recovered.</small></div>}
    {guard && <div className="quality-box"><b>ImageGuard validation: {String(guard.verdict || '')}</b><span>{guard.metrics?.width} × {guard.metrics?.height} pixels · Blur score: {guard.metrics?.blur_score}</span>{guard.warnings?.map((w: string, i: number) => <small key={i}>{w}</small>)}<small>Quality checks only; species and clinical validity are not established.</small></div>}
    {cam?.status === 'available' && safeImage(cam.input_image) && safeImage(cam.overlay) ? <div className="quality-box"><b>Explainable AI · Grad-CAM</b><div style={{display:'grid',gridTemplateColumns:'repeat(2,minmax(0,1fr))',gap:12}}><div><small>Model input</small><img src={cam.input_image} alt="Model input" style={{width:'100%',borderRadius:8}} /></div><div><small>Grad-CAM overlay</small><img src={cam.overlay} alt="Grad-CAM heatmap" style={{width:'100%',borderRadius:8}} /></div></div><small>Explained raw class: {cam.class}. {cam.note}</small></div> : cam && <div className="quality-box"><small>Grad-CAM explanation unavailable. Screening result is unchanged.</small></div>}
    </> : <Empty text={busy ? 'Analyzing image…' : 'Upload an unseen cattle/buffalo image for MobileNetV2 decision-support screening.'} />}</Panel></div>;
}

function Alerts({ data, refresh }: { data: any[]; refresh: () => void }) {
  async function patch(id: string, status: string) { await api(`/alerts/${id}`, { method: 'PATCH', body: JSON.stringify({ status }) }); refresh(); }
  return <Panel title="Health and system alerts"><div className="alert-list">{data.map(a => <div className="alert" key={a._id}><div className={'alertdot ' + a.severity.toLowerCase()} /><div><b>{a.title}</b><p>{a.message}</p><small>{new Date(a.created_at).toLocaleString()}</small></div><div className="alert-actions"><span className={'pill ' + (a.severity === 'HIGH' ? 'red' : a.severity === 'MEDIUM' ? 'amber' : 'green')}>{a.severity}</span>{a.status !== 'Resolved' && <button className="secondary tiny" onClick={() => patch(a._id, 'Resolved')}>Resolve</button>}</div></div>)}{!data.length && <Empty text="No alerts yet." />}</div></Panel>;
}

function FarmerCases() {
  const [data, setData] = useState<any[]>([]);
  const [err, setErr] = useState('');
  async function load() { try { setData(await api('/cases')); } catch (e: any) { setErr(e.message); } }
  useEffect(() => { load(); }, []);
  return <Panel title="Veterinary review cases">{err && <div className="error">{err}</div>}<div className="case-list">{data.map(c => <CaseCard key={c._id} c={c} />)}{!data.length && <Empty text="No veterinary review cases yet. Medium/high AI risks automatically create a case." />}</div></Panel>;
}

function VetCases() {
  const [data, setData] = useState<any[]>([]);
  const [err, setErr] = useState('');
  async function load() { try { setData(await api('/vet/cases')); } catch (e: any) { setErr(e.message); } }
  useEffect(() => { load(); }, []);
  async function claim(id: string) { try { await api(`/vet/cases/${id}/claim`, { method: 'POST' }); load(); } catch (e: any) { setErr(e.message); } }
  return <Panel title="AI-flagged cases awaiting veterinary review">{err && <div className="error">{err}</div>}<div className="case-list">{data.map(c => <div key={c._id}><CaseCard c={c} action={c.status !== 'Resolved' && !c.assigned_vet_id ? <button className="primary tiny" onClick={() => claim(c._id)}>Claim case</button> : undefined} />{c.status === 'In Review' && <VetReviewForm c={c} done={load} />}</div>)}{!data.length && <Empty text="No cases available." />}</div></Panel>;
}

function CaseCard({ c, action }: { c: any; action?: React.ReactNode }) {
  return <div className="case-card"><div className="case-head"><div><span className={'risk ' + String(c.severity || 'MEDIUM').toLowerCase()}>{c.severity}</span><b>{c.animal?.name || 'Animal'} · {c.animal?.tag_number || c.animal_id}</b></div><span className="pill amber">{c.status}</span></div><p><b>AI flag:</b> {c.suspected_label || 'Review required'} {c.ai_confidence != null ? `· ${Math.round(c.ai_confidence * 1000) / 10}%` : ''}</p>{c.farmer && <p><b>Farmer:</b> {c.farmer.name} · {c.farmer.email}</p>}{c.assigned_vet && <p><b>Assigned vet:</b> {c.assigned_vet.name}</p>}{c.distance_km != null && <p><b>Distance from your service location:</b> {c.distance_km} km · radius {c.service_radius_km} km</p>}{c.location_available === false && <p><b>Location:</b> not available for this case</p>}{c.review && <div className="review-box"><b>Verified: {c.review.verified_label}</b>{c.review.disease_confirmed && <span>Confirmed disease for geo monitoring: <b>{c.review.confirmed_disease}</b></span>}<span>{c.review.recommendation}</span>{c.review.diagnosis && <small>Diagnosis note: {c.review.diagnosis}</small>}</div>}{action && <div className="case-actions">{action}</div>}</div>;
}

function VetReviewForm({ c, done }: { c: any; done: () => void }) {
  const [f, setF] = useState<any>({ verified_label: c.suspected_label || '', diagnosis: '', recommendation: '', notes: '', disease_confirmed: false, confirmed_disease: '' });
  const [err, setErr] = useState('');
  async function submit(e: React.FormEvent) { e.preventDefault(); try { await api(`/vet/cases/${c._id}/review`, { method: 'POST', body: JSON.stringify(f) }); done(); } catch (e: any) { setErr(e.message); } }
  return <form className="review-form" onSubmit={submit}><h4>Veterinary verification</h4><input value={f.verified_label} onChange={e => setF({ ...f, verified_label: e.target.value })} placeholder="Verified label" required /><input value={f.diagnosis} onChange={e => setF({ ...f, diagnosis: e.target.value })} placeholder="Diagnosis note (optional)" /><textarea value={f.recommendation} onChange={e => setF({ ...f, recommendation: e.target.value })} placeholder="Recommendation to farmer" required /><label className="checkline"><input type="checkbox" checked={f.disease_confirmed} onChange={e => setF({ ...f, disease_confirmed: e.target.checked })} /> Create a location-risk event only if I am confirming a specific disease</label>{f.disease_confirmed && <input value={f.confirmed_disease} onChange={e => setF({ ...f, confirmed_disease: e.target.value })} placeholder="Specific confirmed disease, e.g. Lumpy Skin Disease" required />}<small className="field-note">Geo risk is created only from veterinarian-confirmed disease events with a usable case location. Generic labels such as “Potentially Unhealthy” are rejected.</small><textarea value={f.notes} onChange={e => setF({ ...f, notes: e.target.value })} placeholder="Internal notes (optional)" />{err && <div className="error">{err}</div>}<button className="primary small">Verify and resolve</button></form>;
}

function VerifiedLabels() {
  const [data, setData] = useState<any[]>([]);
  useEffect(() => { api('/vet/verified-labels').then(setData).catch(() => setData([])); }, []);
  return <Panel title="Your verified labels"><div className="case-list">{data.map(x => <div className="case-card" key={x._id || x.prediction_id}><b>{x.verified_label}</b><p>{x.recommendation}</p><small>{new Date(x.created_at).toLocaleString()}</small></div>)}{!data.length && <Empty text="No verified labels yet." />}</div></Panel>;
}

function AdminUsers() {
  const [data, setData] = useState<any[]>([]);
  const [err, setErr] = useState('');
  async function load() { try { setData(await api('/admin/users')); } catch (e: any) { setErr(e.message); } }
  useEffect(() => { load(); }, []);
  async function update(id: string, patch: any) { try { await api(`/admin/users/${id}`, { method: 'PATCH', body: JSON.stringify(patch) }); load(); } catch (e: any) { setErr(e.message); } }
  return <Panel title="Users and role approvals">{err && <div className="error">{err}</div>}<div className="admin-table">{data.map(u => <div className="admin-row" key={u._id}><div><b>{u.name}</b><small>{u.email}</small></div><span className="pill green">{u.role}</span><span className={'pill ' + (u.status === 'active' ? 'green' : 'amber')}>{u.status}</span><div>{u.role === 'veterinarian' && u.status === 'pending' && <button className="primary tiny" onClick={() => update(u._id, { status: 'active' })}>Approve vet</button>}{u.status === 'active' && u.role !== 'admin' && <button className="secondary tiny" onClick={() => update(u._id, { status: 'disabled' })}>Disable</button>}{u.status === 'disabled' && <button className="secondary tiny" onClick={() => update(u._id, { status: 'active' })}>Enable</button>}</div></div>)}</div></Panel>;
}

function AdminModels() {
  const [d, setD] = useState<any>(null);
  useEffect(() => { api('/admin/models').then(setD).catch(() => {}); }, []);
  const stage1 = d?.stage1_health?.metadata;
  const vision = d?.vision?.metadata;
  return <div className="grid2"><Panel title="Stage-1 health model"><ModelDetails m={stage1} ready={d?.stage1_health?.ready} /><div className="dataset-warning">The included Stage-1 model is an engineering bootstrap trained on synthetic multi-indicator data. Replace it with verified labelled cattle/buffalo health data before clinical claims.</div></Panel><Panel title="MobileNetV2 vision model"><ModelDetails m={vision} ready={d?.vision?.ready} />{vision?.test_metrics && <MetricStrip m={vision.test_metrics} />}</Panel><Panel title="Stage-2 disease model"><div className="model-scope"><b>{d?.stage2_disease?.enabled ? 'Enabled' : 'Safely gated'}</b><span>{d?.stage2_disease?.reason || d?.stage2_disease?.metadata?.source}</span><small>Stage 2 cannot silently use the old synthetic direct-disease classifier.</small></div></Panel></div>;
}
function ModelDetails({ m, ready }: any) { return <div className="result-meta"><div><small>Status</small><b>{ready ? 'Ready' : 'Not ready'}</b></div><div><small>Model</small><b>{m?.model_name || '—'}</b></div><div><small>Version</small><b>{m?.version || '—'}</b></div><div><small>Source</small><b>{m?.source || '—'}</b></div></div>; }
function MetricStrip({ m }: any) { return <div className="metric-strip"><span>Accuracy <b>{Math.round((m.accuracy || 0) * 1000) / 10}%</b></span><span>Macro-F1 <b>{Math.round((m.macro_f1 || 0) * 1000) / 10}%</b></span><span>Balanced <b>{Math.round((m.balanced_accuracy || 0) * 1000) / 10}%</b></span></div>; }

function AdminCases() {
  const [data, setData] = useState<any[]>([]);
  useEffect(() => { api('/admin/cases').then(setData).catch(() => setData([])); }, []);
  return <Panel title="All veterinary cases"><div className="case-list">{data.map(c => <CaseCard key={c._id} c={c} />)}{!data.length && <Empty text="No cases yet." />}</div></Panel>;
}


function getBrowserPosition(): Promise<{ latitude: number; longitude: number; accuracy_m: number }> {
  return new Promise((resolve, reject) => {
    if (!navigator.geolocation) return reject(new Error('This browser does not support geolocation.'));
    navigator.geolocation.getCurrentPosition(
      pos => resolve({ latitude: pos.coords.latitude, longitude: pos.coords.longitude, accuracy_m: pos.coords.accuracy }),
      err => reject(new Error(err.message || 'Unable to read device location.')),
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
    );
  });
}

function LocationSummary({ location }: { location: any }) {
  if (!location) return <div className="empty compact">No location saved yet.</div>;
  const c = location.point?.coordinates || [];
  return <div className="location-summary"><div><small>Coordinates</small><b>{c.length === 2 ? `${Number(c[1]).toFixed(6)}, ${Number(c[0]).toFixed(6)}` : '—'}</b></div><div><small>Source</small><b>{String(location.source || '—').replaceAll('_', ' ')}</b></div><div><small>Accuracy</small><b>{location.accuracy_m != null ? `${Math.round(location.accuracy_m)} m` : 'User-confirmed manual'}</b></div><div><small>Geo status</small><b>{location.usable_for_geo ? 'Usable' : 'Needs better location quality'}</b></div>{location.label && <div><small>Label</small><b>{location.label}</b></div>}</div>;
}

function GovernmentVeterinaryContactsV4B() {
  const [directory, setDirectory] = useState<any>(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState('');
  const [phoneOnly, setPhoneOnly] = useState(false);
  useEffect(() => {
    let active = true;
    api('/government-veterinary-contacts').then((d: any) => { if (active) setDirectory(d); }).catch((e: any) => { if (active) setError(e.message || 'Directory unavailable'); });
    return () => { active = false; };
  }, []);
  const rows: any[] = Array.isArray(directory?.facilities) ? directory.facilities : [];
  const filtered = rows.filter(v => (!phoneOnly || !!v.phone) && `${v.name} ${v.region}`.toLowerCase().includes(query.trim().toLowerCase()));
  return <section className="panel location-v4-wide">
    <div className="panel-title"><h3>Government veterinary contacts — ICT</h3></div>
    <p className="helper">Published government focal-person contacts. Separate from nearby mapped clinics; no verified coordinates or distances. Confirm availability and livestock expertise before visiting.</p>
    {error && <div className="error">{error}</div>}
    {!directory && !error && <div className="info">Loading government contacts...</div>}
    {directory && <>
      <div className="button-row">
        {directory.department_phone && <a className="secondary map-link" href={'tel:'+String(directory.department_phone).replace(/[^+0-9]/g,'')}>Department contact: {directory.department_phone}</a>}
        <a className="secondary map-link" href="https://ictadministration.gov.pk/livestock-dairy-development/" target="_blank" rel="noreferrer">Official directory</a>
      </div>
      <div className="location-v4-filters"><div><label>Search government facility</label><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Facility or region" /></div><label className="checkline"><input type="checkbox" checked={phoneOnly} onChange={e=>setPhoneOnly(e.target.checked)} /> Phone listed only</label></div>
      <p className="helper">{filtered.length} of {rows.length} government listings · {filtered.filter(v=>v.phone).length} with published contact.</p>
      <div className="nearby-list location-v4-results">{filtered.map(v=><div className="nearby-card external-vet-card" key={v.name}><div><b>{v.name}</b><small>{v.region}</small><small>Published focal person · not FarmGuardAI approved</small>{v.phone ? <small>{v.phone} <a href={'tel:'+String(v.phone).replace(/[^+0-9]/g,'')}>Call</a></small> : <small>Phone not listed; use department contact.</small>}<div className="external-actions"><a className="secondary tiny map-link" href={'https://www.google.com/maps/search/?api=1&query='+encodeURIComponent(String(v.name).replace(/^CVH /,'Civil Veterinary Hospital ').replace(/^CVC /,'Civil Veterinary Centre ')+' Islamabad Pakistan')} target="_blank" rel="noreferrer">Search on Google Maps</a></div></div></div>)}</div>
      {!filtered.length && <Empty text="No government contacts match these filters." />}
    </>}
  </section>;
}

function FarmerLocation({ refresh }: { refresh: () => void }) {
  const [data, setData] = useState<any>(null);
  const [vets, setVets] = useState<any[]>([]);
  const [risk, setRisk] = useState<any>(null);
  const [externalVets, setExternalVets] = useState<any[]>([]);
  const [externalMeta, setExternalMeta] = useState<any>(null);
  const [externalBusy, setExternalBusy] = useState(false);
  const [searchRadius, setSearchRadius] = useState(25);
  const radiusRef = useRef(25);
  const externalRequest = useRef(0);
  const [vetQuery, setVetQuery] = useState('');
  const [phoneOnly, setPhoneOnly] = useState(false);
  const [vetType, setVetType] = useState('all');
  const [focusVet, setFocusVet] = useState<any>(null);
  const [livePoint, setLivePoint] = useState<any>(null);
  const [label, setLabel] = useState('Farm location');
  const [manual, setManual] = useState<any>({ latitude: '', longitude: '', confirmed_real_world: false });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [info, setInfo] = useState('');

  const [geofence, setGeofence] = useState<any>(null);
  const [geofenceEvents, setGeofenceEvents] = useState<any[]>([]);
  const [geofenceForm, setGeofenceForm] = useState<any>({
    radius_m: 100,
    hysteresis_m: 10,
    max_accuracy_m: 30,
    required_confirmations: 3,
  });
  const [tracking, setTracking] = useState(false);
  const [liveResult, setLiveResult] = useState<any>(null);

  const watchIdRef = useRef<number | null>(null);
  const positionBusyRef = useRef(false);

  async function loadExternalVets(radius = radiusRef.current) {
    const request = ++externalRequest.current;
    setExternalBusy(true);
    setExternalVets([]);
    setExternalMeta(null);
    setFocusVet(null);
    try {
      const ev = await api(`/external-vets?radius_km=${radius}`);
      if (request !== externalRequest.current) return;
      setExternalMeta(ev);
      setExternalVets(ev.vets || []);
    } catch (e: any) {
      if (request !== externalRequest.current) return;
      setExternalMeta({ enabled: true, error: e.message });
      setExternalVets([]);
    } finally {
      if (request === externalRequest.current) setExternalBusy(false);
    }
  }

  async function loadGeofence() {
    try {
      const response = await api('/geofence');
      const gf = response?.geofence || null;
      setGeofence(gf);

      if (gf) {
        setGeofenceForm({
          radius_m: gf.radius_m ?? 100,
          hysteresis_m: gf.hysteresis_m ?? 10,
          max_accuracy_m: gf.max_accuracy_m ?? 30,
          required_confirmations: gf.required_confirmations ?? 3,
        });
      }

      const events = await api('/geofence/events');
      setGeofenceEvents(Array.isArray(events) ? events : []);
    } catch {
      setGeofence(null);
      setGeofenceEvents([]);
    }
  }

  async function load() {
    try {
      const loc = await api('/location');
      setData(loc);

      if (loc?.location?.label) setLabel(loc.location.label);

      if (loc?.location?.usable_for_geo) {
        const [nv, lr] = await Promise.all([
          api('/nearby-vets'),
          api('/geo/local-risk'),
        ]);
        setVets(nv.vets || []);
        setRisk(lr);
        await loadExternalVets();
      } else {
        setVets([]);
        setRisk(null);
        ++externalRequest.current;
        setExternalBusy(false);
        setFocusVet(null);
        setExternalVets([]);
        setExternalMeta(null);
      }
    } catch (e: any) {
      setErr(e.message);
    }
  }

  useEffect(() => {
    load();
    loadGeofence();

    return () => {
      if (watchIdRef.current !== null && navigator.geolocation) {
        navigator.geolocation.clearWatch(watchIdRef.current);
        watchIdRef.current = null;
      }
    };
  }, []);

  async function saveGPS() {
    setBusy(true);
    setErr('');
    setInfo('');

    try {
      const pos = await getBrowserPosition();
      const r = await api('/location', {
        method: 'PUT',
        body: JSON.stringify({
          ...pos,
          source: 'browser_geolocation',
          label,
          consent: true,
        }),
      });

      setInfo(
        r.usable_for_geo
          ? 'Real device location saved and accepted for geospatial matching.'
          : 'Location saved, but accuracy is too low for geospatial matching. Move to a clearer GPS/Wi-Fi position and try again.'
      );

      await load();
      await loadGeofence();
      refresh();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function saveManual(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr('');
    setInfo('');

    try {
      await api('/location', {
        method: 'PUT',
        body: JSON.stringify({
          latitude: Number(manual.latitude),
          longitude: Number(manual.longitude),
          source: 'manual',
          label,
          consent: true,
          confirmed_real_world: manual.confirmed_real_world,
        }),
      });

      setInfo('User-confirmed real-world coordinates saved.');
      await load();
      await loadGeofence();
      refresh();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  function stopLiveTracking(showMessage = true) {
    if (watchIdRef.current !== null && navigator.geolocation) {
      navigator.geolocation.clearWatch(watchIdRef.current);
    }

    watchIdRef.current = null;
    positionBusyRef.current = false;
    setTracking(false);
    setLivePoint(null);

    if (showMessage) {
      setInfo('Live geofence tracking stopped.');
    }
  }

  async function remove() {
    if (!confirm('Remove your saved farm location? This will also remove the active farm geofence.')) return;

    stopLiveTracking(false);
    setBusy(true);
    setErr('');
    setInfo('');

    try {
      await api('/location', { method: 'DELETE' });
      setGeofence(null);
      setLiveResult(null);
      setInfo('Location and active geofence removed.');
      await load();
      await loadGeofence();
      refresh();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function configureGeofence() {
    setBusy(true);
    setErr('');
    setInfo('');

    try {
      if (!data?.location?.usable_for_geo) {
        throw new Error('Save a usable real-world farm location first.');
      }

      const response = await api('/geofence', {
        method: 'PUT',
        body: JSON.stringify({
          enabled: true,
          radius_m: Number(geofenceForm.radius_m),
          hysteresis_m: Number(geofenceForm.hysteresis_m),
          max_accuracy_m: Number(geofenceForm.max_accuracy_m),
          required_confirmations: Number(geofenceForm.required_confirmations),
        }),
      });

      setGeofence(response.geofence || null);
      setLiveResult(null);
      setInfo('Farm geofence configured. The current saved farm location is now the fixed geofence centre.');
      await loadGeofence();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  function startLiveTracking() {
    setErr('');
    setInfo('');

    if (!navigator.geolocation) {
      setErr('This browser does not support geolocation.');
      return;
    }

    if (!geofence) {
      setErr('Configure the farm geofence before starting live tracking.');
      return;
    }

    if (watchIdRef.current !== null) return;

    const watchId = navigator.geolocation.watchPosition(
      pos => {
        setLivePoint({latitude:pos.coords.latitude, longitude:pos.coords.longitude, accuracy_m:pos.coords.accuracy});
        if (positionBusyRef.current) return;
        positionBusyRef.current = true;

        api('/geofence/position', {
          method: 'POST',
          body: JSON.stringify({
            latitude: pos.coords.latitude,
            longitude: pos.coords.longitude,
            accuracy_m: pos.coords.accuracy,
            consent: true,
          }),
        })
          .then((result: any) => {
            setLiveResult({ ...result, read_at: new Date().toISOString() });

            if (result.accepted) {
              setGeofence((previous: any) => {
                if (!previous) return previous;

                return {
                  ...previous,
                  state: result.state,
                  pending_state: result.pending_state,
                  pending_count: result.pending_count,
                  last_distance_m: result.distance_m,
                  last_accuracy_m: result.accuracy_m,
                  last_checked_at: new Date().toISOString(),
                };
              });
            }

            if (result.transition === 'exited') {
              setInfo(`Geofence EXIT confirmed at approximately ${Math.round(result.distance_m)} m from the farm centre.`);
              loadGeofence();
              refresh();
            } else if (result.transition === 'entered') {
              setInfo('Geofence ENTRY confirmed. The tracked device is back inside the farm zone.');
              loadGeofence();
              refresh();
            }
          })
          .catch((e: any) => setErr(e.message))
          .finally(() => {
            positionBusyRef.current = false;
          });
      },
      geoError => {
        setErr(geoError.message || 'Unable to read live device location.');
      },
      {
        enableHighAccuracy: true,
        timeout: 15000,
        maximumAge: 0,
      },
    );

    watchIdRef.current = watchId;
    setTracking(true);
    setInfo('Live geofence tracking started. Keep this page open while testing the farm boundary.');
  }

  const currentState = liveResult?.state || geofence?.state || 'unknown';
  const pendingState = liveResult?.pending_state ?? geofence?.pending_state ?? null;
  const pendingCount = liveResult?.pending_count ?? geofence?.pending_count ?? 0;
  const requiredConfirmations =
    liveResult?.required_confirmations ??
    geofence?.required_confirmations ??
    geofenceForm.required_confirmations;

  const filteredVets = externalVets.filter(v => {
    const text = `${v.name || ''} ${v.address || ''} ${v.specialty || ''}`.toLowerCase();
    const match = vetType === 'all' || (vetType === 'public' && /government|civil veterinary|govt/.test(text)) || (vetType === 'livestock' && /livestock|cattle|buffalo|bovine/.test(text)) || (vetType === 'pet' && /\bpets?\b|companion animal/.test(text));
    return match && (!phoneOnly || !!v.phone) && text.includes(vetQuery.trim().toLowerCase());
  });
  return (
    <div className="grid2 geo-grid location-v4">
      <section className="panel location-v4-wide">
        <div className="panel-title"><h3>Farm & veterinary map</h3></div>
        <p className="helper">Explore saved farm, live device and matching public listings. Distances are straight-line estimates.</p>
        <LocationMapV2 location={data?.location} geofence={geofence} live={livePoint} vets={filteredVets} focusVet={focusVet} />
        {!data?.location && <Empty text="Save a farm location to display the map." />}
      </section>
      <Panel title="Farm location">
        <p className="helper">
          Use the device/browser location for real GPS/Wi-Fi positioning. On production domains, browser geolocation requires HTTPS.
          Manual coordinates are accepted only after explicit real-world confirmation.
        </p>

        <LocationSummary location={data?.location} />

        <label>Location label</label>
        <input value={label} onChange={e => setLabel(e.target.value)} placeholder="Farm / village / site label" />

        {err && <div className="error">{err}</div>}
        {info && <div className="info">{info}</div>}

        <div className="button-row">
          <button className="primary" onClick={saveGPS} disabled={busy}>
            <MapPin size={18} /> {busy ? 'Reading location...' : 'Use my current device location'}
          </button>

          {data?.location && (
            <button className="secondary" onClick={remove} disabled={busy}>Remove</button>
          )}
        </div>

        <form className="manual-geo" onSubmit={saveManual}>
          <h4>Manual fallback</h4>
          <div className="form-grid">
            <input
              type="number"
              step="any"
              placeholder="Latitude"
              value={manual.latitude}
              onChange={e => setManual({ ...manual, latitude: e.target.value })}
              required
            />
            <input
              type="number"
              step="any"
              placeholder="Longitude"
              value={manual.longitude}
              onChange={e => setManual({ ...manual, longitude: e.target.value })}
              required
            />
          </div>

          <label className="checkline">
            <input
              type="checkbox"
              checked={manual.confirmed_real_world}
              onChange={e => setManual({ ...manual, confirmed_real_world: e.target.checked })}
            />
            I confirm these coordinates represent the real farm/site location
          </label>

          <button className="secondary" disabled={busy || !manual.confirmed_real_world}>
            Save confirmed coordinates
          </button>
        </form>
      </Panel>

      <Panel title="Live farm geofence">
        <p className="helper">
          The saved farm location becomes a fixed geofence centre. Your phone or device location is monitored continuously while live tracking is active.
          Poor GPS readings are ignored and boundary changes require consecutive confirmations.
        </p>

        {!data?.location?.usable_for_geo && (
          <div className="notice">
            Save an accurate real-world farm location before creating the geofence.
          </div>
        )}

        <div className="form-grid">
          <div>
            <label>Radius (metres)</label>
            <input
              type="number"
              min="10"
              max="10000"
              value={geofenceForm.radius_m}
              disabled={tracking}
              onChange={e => setGeofenceForm({ ...geofenceForm, radius_m: Number(e.target.value) })}
            />
          </div>

          <div>
            <label>Boundary buffer (metres)</label>
            <input
              type="number"
              min="0"
              value={geofenceForm.hysteresis_m}
              disabled={tracking}
              onChange={e => setGeofenceForm({ ...geofenceForm, hysteresis_m: Number(e.target.value) })}
            />
          </div>

          <div>
            <label>Required GPS accuracy</label>
            <input
              type="number"
              min="5"
              max="250"
              value={geofenceForm.max_accuracy_m}
              disabled={tracking}
              onChange={e => setGeofenceForm({ ...geofenceForm, max_accuracy_m: Number(e.target.value) })}
            />
          </div>

          <div>
            <label>Confirmations</label>
            <input
              type="number"
              min="1"
              max="10"
              value={geofenceForm.required_confirmations}
              disabled={tracking}
              onChange={e => setGeofenceForm({ ...geofenceForm, required_confirmations: Number(e.target.value) })}
            />
          </div>
        </div>

        <div className="button-row">
          <button
            className="secondary"
            onClick={configureGeofence}
            disabled={busy || tracking || !data?.location?.usable_for_geo}
          >
            <Settings2 size={17} /> {geofence ? 'Reset / update geofence' : 'Configure geofence'}
          </button>

          {!tracking ? (
            <button className="primary" onClick={startLiveTracking} disabled={!geofence}>
              <Navigation size={17} /> Start live tracking
            </button>
          ) : (
            <button className="secondary" onClick={() => stopLiveTracking()}>
              Stop live tracking
            </button>
          )}
        </div>

        {geofence && (
          <>
            <div className="result-meta">
              <div><small>Tracking</small><b>{tracking ? 'LIVE' : 'Stopped'}</b></div>
              <div><small>Geofence state</small><b>{String(currentState).toUpperCase()}</b></div>
              <div><small>Radius</small><b>{geofence.radius_m} m</b></div>
              <div>
                <small>Last distance</small>
                <b>
                  {liveResult?.distance_m != null
                    ? `${Math.round(liveResult.distance_m)} m`
                    : geofence.last_distance_m != null
                      ? `${Math.round(geofence.last_distance_m)} m`
                      : '-'}
                </b>
              </div>
              <div>
                <small>GPS accuracy</small>
                <b>
                  {liveResult?.accuracy_m != null
                    ? `${Math.round(liveResult.accuracy_m)} m`
                    : geofence.last_accuracy_m != null
                      ? `${Math.round(geofence.last_accuracy_m)} m`
                      : '-'}
                </b>
              </div>
              <div>
                <small>Confirmation</small>
                <b>
                  {pendingState
                    ? `${pendingCount}/${requiredConfirmations} ${String(pendingState).toUpperCase()}`
                    : 'Stable'}
                </b>
              </div>
            </div>

            {currentState === 'inside' && <div className="info">Inside farm zone</div>}
            {currentState === 'outside' && <div className="error">Outside farm zone</div>}

            {currentState === 'unknown' && (
              <div className="notice">
                Waiting for enough accurate GPS readings to establish the initial geofence state.
              </div>
            )}

            {liveResult?.accepted === false && (
              <div className="notice">
                Latest GPS reading was ignored because its accuracy was {Math.round(liveResult.accuracy_m)} m while this geofence requires{' '}
                {Math.round(liveResult.required_accuracy_m)} m or better.
              </div>
            )}

            <div className="model-scope">
              <b>Boundary protection</b>
              <span>{geofence.radius_m} m radius with +/- {geofence.hysteresis_m} m hysteresis.</span>
              <small>
                A state change requires {geofence.required_confirmations} consecutive accepted readings.
                Continuous exact movement coordinates are not stored in the database.
              </small>
            </div>
          </>
        )}

        <h4>Recent geofence events</h4>

        {geofenceEvents.length ? (
          <div className="nearby-list">
            {geofenceEvents.slice(0, 8).map(event => (
              <div className="nearby-card" key={event._id}>
                <div>
                  <b>{event.event_type === 'exited' ? 'Farm zone exited' : 'Farm zone entered'}</b>
                  <small>{new Date(event.created_at).toLocaleString()}</small>
                  <small>GPS accuracy: {Math.round(event.accuracy_m)} m</small>
                </div>
                <div className="distance">
                  {Math.round(event.distance_m)} m
                  <small>radius {Math.round(event.radius_m)} m</small>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <Empty text="No confirmed geofence entry or exit events yet." />
        )}
      </Panel>

      <Panel title="FarmGuardAI approved veterinarians">
        <p className="helper">
          These veterinarians are registered and approved inside FarmGuardAI and can participate in the case-review workflow.
        </p>
        {vets.length ? (
          <div className="nearby-list">
            {vets.map(v => (
              <div className="nearby-card" key={v.vet_id}>
                <div>
                  <b>{v.clinic_name || v.name}</b>
                  <small>{v.name} · {v.email}</small>
                  {v.contact_phone && <small>{v.contact_phone}</small>}
                  {v.location_label && <small>{v.location_label}</small>}
                </div>
                <div className="distance">
                  {v.distance_km} km
                  <small>service radius {v.service_radius_km} km</small>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <Empty
            text={
              data?.location?.usable_for_geo
                ? 'No FarmGuardAI-approved veterinarian currently covers this location.'
                : 'Save a usable farm location to find nearby veterinarians.'
            }
          />
        )}
      </Panel>

      <section className="panel location-v4-wide"><div className="panel-title"><h3>Nearby public veterinary services</h3></div>
        <p className="helper">
          FarmGuardAI searches a downloaded OpenStreetMap / Geofabrik directory locally. Listings may be incomplete or outdated.
          No Google API key, card, or paid Maps billing is required. These are external public listings and are not automatically FarmGuardAI-approved.
        </p>

        <div className="location-v4-filters">
          <div><label>Search radius (km)</label><select value={searchRadius} onChange={e => {const radius=Number(e.target.value); radiusRef.current=radius; setSearchRadius(radius); if(data?.location?.usable_for_geo) void loadExternalVets(radius);}} disabled={busy || !data?.location?.usable_for_geo}>{[5,10,25,50].map(n => <option key={n} value={n}>{n} km</option>)}</select></div>
          <div><label>Search name or address</label><input value={vetQuery} onChange={e=>setVetQuery(e.target.value)} placeholder="Find a facility" /></div>
          <div><label>Listing keywords (not verified specialty)</label><select value={vetType} onChange={e=>setVetType(e.target.value)}><option value="all">All listings</option><option value="public">Government / civil keywords</option><option value="livestock">Livestock keywords</option><option value="pet">Pet keywords</option></select></div>
          <label className="checkline"><input type="checkbox" checked={phoneOnly} onChange={e=>setPhoneOnly(e.target.checked)} /> Phone listed only</label>
        </div>
        <p className="helper">{filteredVets.length} matching of {externalVets.length} returned listings · {filteredVets.filter(v=>v.phone).length} with phone. Unknown specialty remains unclassified.</p>
        {externalMeta?.stale && <div className="notice">Cached listings: provider temporarily unavailable. Confirm details before visiting.</div>}
        {externalBusy && <div className="info">Searching local veterinary directory...</div>}
        {externalMeta?.error && <div className="error">{externalMeta.error}</div>}
        {externalMeta?.enabled === false && (
          <div className="notice">
            Automatic external discovery is disabled on this deployment. You can still open a live Google Maps search below.
          </div>
        )}

        {filteredVets.length ? (
          <div className="nearby-list location-v4-results">
            {filteredVets.map((v, index) => (
              <div className="nearby-card external-vet-card" key={v.external_id}>
                <div>
                  <b>{v.name}</b>
                  {index === 0 && <small>Nearest matching listing</small>}
                  {v.address && <small>{v.address}</small>}
                  {v.phone ? <small>{v.phone} <a href={"tel:"+String(v.phone).replace(/[^+0-9]/g, "")}>Call</a></small> : <small>Phone not listed</small>}
                  {v.directions_url && <a href={v.directions_url} target="_blank" rel="noreferrer">Directions</a>}
                  {v.opening_hours && <small>Hours: {v.opening_hours}</small>}
                  {v.specialty && <small>Specialty tag: {v.specialty}</small>}
                  <small><span className="osm-attribution">OpenStreetMap</span> listing · not FarmGuardAI verified</small>

                  <div className="external-actions">
                    <button type="button" className="secondary tiny" onClick={()=>{setFocusVet({id:v.external_id}); document.getElementById("location-v4-map")?.scrollIntoView({block:"center",behavior:"smooth"});}}>Show on map</button>
                    {v.google_maps_url && (
                      <a className="secondary tiny map-link" href={v.google_maps_url} target="_blank" rel="noreferrer">
                        <ExternalLink size={14} /> Open in Google Maps
                      </a>
                    )}
                    {v.osm_url && (
                      <a className="secondary tiny map-link" href={v.osm_url} target="_blank" rel="noreferrer">
                        <ExternalLink size={14} /> Open in OpenStreetMap
                      </a>
                    )}
                    {v.website_url && (
                      <a className="secondary tiny map-link" href={v.website_url} target="_blank" rel="noreferrer">
                        <ExternalLink size={14} /> Website
                      </a>
                    )}
                  </div>
                </div>
                <div className="distance">
                  {v.distance_km != null ? `${v.distance_km} km` : 'Distance unavailable'}
                  <small>public map listing</small>
                </div>
              </div>
            ))}
          </div>
        ) : (
          !externalBusy &&
          data?.location?.usable_for_geo &&
          externalMeta?.enabled !== false && (
            <Empty text={externalVets.length ? "No listings match these filters." : "No mapped veterinary services were returned inside the configured search radius."} />
          )
        )}

        <div className="button-row">
          {data?.location?.usable_for_geo && (
            <button className="secondary" onClick={()=>void loadExternalVets()} disabled={externalBusy || busy}>
              {externalBusy ? 'Searching...' : 'Refresh public suggestions'}
            </button>
          )}
          {data?.location?.usable_for_geo && (
            <a className="primary map-link" href={externalMeta?.google_maps_search_url || `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`veterinary clinic or livestock hospital near ${data.location.point.coordinates[1]},${data.location.point.coordinates[0]}`)}`} target="_blank" rel="noreferrer">
              <ExternalLink size={16} /> Search directly on Google Maps
            </a>
          )}
        </div>

        {externalMeta?.attribution_url && (
          <small className="osm-credit">
            Data:{' '}
            <a href={externalMeta.attribution_url} target="_blank" rel="noreferrer">
              © OpenStreetMap contributors
            </a>
          </small>
        )}

        <div className="disclaimer">
          Public map listings can include companion-animal clinics and may be incomplete or outdated.
          Confirm cattle/buffalo expertise, current availability and contact details before relying on a suggested provider.
        </div>
      </section>

      <GovernmentVeterinaryContactsV4B />

      <Panel title="Local verified disease activity">
        {risk?.available ? (
          <div className="risk-overview">
            <span className={'risk ' + String(risk.risk_level || 'LOW').toLowerCase()}>{risk.risk_level}</span>
            <b>{risk.verified_events} verified event(s) within {risk.radius_km} km / {risk.window_days} days</b>
            {risk.nearest_event_km != null && <small>Nearest verified event: {risk.nearest_event_km} km</small>}
            {risk.disease_groups?.map((g: any) => (
              <div className="barrow" key={g.disease}>
                <span>{g.disease}</span>
                <b>{g.verified_events} · nearest {g.nearest_distance_km} km</b>
              </div>
            ))}
            <div className="disclaimer">
              This is an operational proximity indicator based only on veterinarian-confirmed disease events.
              It is not a transmission forecast.
            </div>
          </div>
        ) : (
          <Empty text="A usable saved location is required for local disease-activity awareness." />
        )}
      </Panel>
    </div>
  );
}

function VetServiceArea({ refresh }: { refresh: () => void }) {
  const [data, setData] = useState<any>(null);
  const [f, setF] = useState<any>({ label: 'Veterinary service location', clinic_name: '', contact_phone: '', service_radius_km: 50, public_location: false });
  const [manual, setManual] = useState<any>({ latitude: '', longitude: '', confirmed_real_world: false });
  const [busy, setBusy] = useState(false); const [err, setErr] = useState(''); const [info, setInfo] = useState('');
  async function load() { try { const d = await api('/location'); setData(d); setF((x: any) => ({ ...x, label: d.location?.label || x.label, clinic_name: d.vet_profile?.clinic_name || '', contact_phone: d.vet_profile?.contact_phone || '', service_radius_km: d.vet_profile?.service_radius_km || d.settings?.default_vet_radius_km || 50, public_location: !!d.vet_profile?.public_location })); } catch (e: any) { setErr(e.message); } }
  useEffect(() => { load(); }, []);
  function payloadBase() { return { label: f.label, clinic_name: f.clinic_name, contact_phone: f.contact_phone, service_radius_km: Number(f.service_radius_km), public_location: !!f.public_location, consent: true }; }
  async function saveGPS() { setBusy(true); setErr(''); setInfo(''); try { const pos = await getBrowserPosition(); const r = await api('/location', { method: 'PUT', body: JSON.stringify({ ...payloadBase(), ...pos, source: 'browser_geolocation' }) }); setInfo(r.usable_for_geo ? 'Service location saved. Farmers inside your configured radius can now find you when publication is enabled.' : 'Location saved but not accurate enough to publish. Try again from a better position.'); await load(); refresh(); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } }
  async function saveManual(e: React.FormEvent) { e.preventDefault(); setBusy(true); setErr(''); try { await api('/location', { method: 'PUT', body: JSON.stringify({ ...payloadBase(), latitude: Number(manual.latitude), longitude: Number(manual.longitude), source: 'manual', confirmed_real_world: manual.confirmed_real_world }) }); setInfo('Confirmed service coordinates saved.'); await load(); refresh(); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } }
  async function republish() { if (!data?.location) return setErr('Save a location first.'); if (!['manual', 'browser_geolocation'].includes(data.location.source)) return setErr('This legacy location must be captured or manually re-confirmed before it can be published.'); const c = data.location.point?.coordinates || []; try { await api('/location', { method: 'PUT', body: JSON.stringify({ ...payloadBase(), latitude: c[1], longitude: c[0], accuracy_m: data.location.accuracy_m, source: data.location.source, confirmed_real_world: data.location.source === 'manual', consent: true }) }); setInfo('Service profile updated.'); await load(); refresh(); } catch (e: any) { setErr(e.message); } }
  return <div className="grid2 geo-grid"><Panel title="Veterinary service location"><p className="helper">Only approved vets can use this page. Exact coordinates are not returned to farmers; they receive distance, contact details and service-radius availability.</p><LocationSummary location={data?.location} /><label>Clinic / service name</label><input value={f.clinic_name} onChange={e => setF({ ...f, clinic_name: e.target.value })} placeholder="Clinic or mobile service name" /><label>Contact phone (optional)</label><input value={f.contact_phone} onChange={e => setF({ ...f, contact_phone: e.target.value })} placeholder="Public contact number" /><label>Location label</label><input value={f.label} onChange={e => setF({ ...f, label: e.target.value })} /><label>Service radius (km)</label><input type="number" min="1" max={data?.settings?.max_vet_radius_km || 250} step="1" value={f.service_radius_km} onChange={e => setF({ ...f, service_radius_km: Number(e.target.value) })} /><label className="checkline"><input type="checkbox" checked={f.public_location} onChange={e => setF({ ...f, public_location: e.target.checked })} /> Publish my service area so nearby farmers can discover me</label>{err && <div className="error">{err}</div>}{info && <div className="info">{info}</div>}<div className="button-row"><button className="primary" onClick={saveGPS} disabled={busy}><Navigation size={18} /> Use current device location</button>{data?.location && <button className="secondary" onClick={republish}>Save profile/radius</button>}</div><form className="manual-geo" onSubmit={saveManual}><h4>Manual clinic-coordinate fallback</h4><div className="form-grid"><input type="number" step="any" placeholder="Latitude" value={manual.latitude} onChange={e => setManual({ ...manual, latitude: e.target.value })} required /><input type="number" step="any" placeholder="Longitude" value={manual.longitude} onChange={e => setManual({ ...manual, longitude: e.target.value })} required /></div><label className="checkline"><input type="checkbox" checked={manual.confirmed_real_world} onChange={e => setManual({ ...manual, confirmed_real_world: e.target.checked })} /> These are the real clinic/service coordinates</label><button className="secondary" disabled={!manual.confirmed_real_world || busy}>Save confirmed coordinates</button></form></Panel><Panel title="How service matching works"><div className="model-scope"><b>Real distance matching</b><span>MongoDB GeoJSON/2dsphere is used for candidate lookup and WGS84 Haversine distance is used for the displayed distance.</span><small>A geo-located case can only be claimed when it falls inside your configured service radius. Locationless legacy cases are clearly marked.</small></div><div className="model-scope"><b>Privacy</b><span>Farmers do not receive your exact coordinates through nearby-vet results.</span><small>Disable “Publish my service area” any time to stop location-based discovery.</small></div></Panel></div>;
}

function AdminGeoOversight({ refresh }: { refresh: () => void }) {
  const [d, setD] = useState<any>(null); const [settings, setSettings] = useState<any>({}); const [err, setErr] = useState(''); const [info, setInfo] = useState('');
  async function load() { try { const x = await api('/admin/geo/overview'); setD(x); setSettings(x.settings || {}); } catch (e: any) { setErr(e.message); } }
  useEffect(() => { load(); }, []);
  async function save(e: React.FormEvent) { e.preventDefault(); try { const r = await api('/admin/geo/settings', { method: 'PATCH', body: JSON.stringify(settings) }); setSettings(r); setInfo('Geo settings updated.'); await load(); refresh(); } catch (e: any) { setErr(e.message); } }
  const fields: [string, string][] = [['max_gps_accuracy_m', 'Maximum browser GPS accuracy (m)'], ['default_vet_radius_km', 'Default vet service radius (km)'], ['max_vet_radius_km', 'Maximum allowed vet radius (km)'], ['risk_radius_km', 'Local risk radius (km)'], ['risk_window_days', 'Risk lookback window (days)'], ['risk_medium_count', 'MEDIUM threshold: verified events of same disease'], ['risk_high_count', 'HIGH threshold: verified events of same disease'], ['alert_radius_km', 'Location alert radius (km)'], ['external_vet_search_radius_km', 'External veterinary search radius (km, max 50)'], ['external_vet_max_results', 'External veterinary suggestions (1–50)']];
  return <div className="grid2 geo-grid"><Panel title="Geospatial coverage"><div className="cards geo-cards"><div className="card"><div><div className="metric">{d?.farmers_with_usable_location || 0}</div><div className="muted">Farmers with usable location</div></div></div><div className="card"><div><div className="metric">{d?.published_vets || 0}</div><div className="muted">Published vets</div></div></div><div className="card"><div><div className="metric">{d?.verified_disease_events || 0}</div><div className="muted">Verified disease events</div></div></div></div><div className="disclaimer">{d?.privacy_note}</div></Panel><Panel title="Geo policy settings"><form onSubmit={save}><div className="form-grid">{fields.map(([key, label]) => <div key={key}><label>{label}</label><input type="number" step="any" value={settings?.[key] ?? ''} onChange={e => setSettings({ ...settings, [key]: Number(e.target.value) })} /></div>)}</div>{err && <div className="error">{err}</div>}{info && <div className="info">{info}</div>}<button className="primary small"><Settings2 size={17} /> Save geo settings</button></form></Panel><Panel title="Recent veterinarian-confirmed geo events"><div className="case-list">{d?.recent_events?.map((e: any) => <div className="case-card" key={e._id}><b>{e.canonical_disease || e.confirmed_disease}</b><p>Verified {new Date(e.verified_at).toLocaleString()}</p><small>Case {e.case_id} · source {String(e.source || '').replaceAll('_', ' ')}</small></div>)}{!d?.recent_events?.length && <Empty text="No veterinarian-confirmed disease events with usable location yet." />}</div></Panel></div>;
}

function Reports() {
  const [d, setD] = useState<any>(null);
  const [downloading, setDownloading] = useState(false);
  const [err, setErr] = useState('');
  useEffect(() => { api('/reports/summary').then(setD).catch((e: any) => setErr(e.message)); }, []);

  async function savePdf() {
    setDownloading(true);
    setErr('');
    try {
      await downloadApiFile('/reports/pdf', 'FarmGuardAI_Health_Report.pdf');
    } catch (e: any) {
      setErr(e.message || 'Could not generate PDF report.');
    } finally {
      setDownloading(false);
    }
  }

  return <div className="report-page">
    <div className="report-actions">
      <div>
        <b>Farmer health report</b>
        <small>Download a PDF containing your animals, AI results, alerts and veterinary cases.</small>
      </div>
      <button className="primary" onClick={savePdf} disabled={downloading}>
        <Download size={18} /> {downloading ? 'Generating PDF...' : 'Generate & save PDF'}
      </button>
    </div>
    {err && <div className="error">{err}</div>}
    <div className="grid2">
      <Panel title="Prediction distribution">{d?.prediction_distribution?.length ? d.prediction_distribution.map((x: any) => <div className="barrow" key={x.label}><span>{x.label}</span><b>{x.count}</b></div>) : <Empty text="No prediction data yet." />}</Panel>
      <Panel title="Alert severity">{d?.alert_severity?.length ? d.alert_severity.map((x: any) => <div className="barrow" key={x.label}><span>{x.label}</span><b>{x.count}</b></div>) : <Empty text="No alert data yet." />}</Panel>
    </div>
    {d?.generated_at && <div className="report-generated">Summary refreshed {new Date(d.generated_at).toLocaleString()}.</div>}
  </div>;
}
