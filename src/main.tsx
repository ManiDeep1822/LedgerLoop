import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { newTrialId, request, RequestError } from './api';
import './style.css';

type Setup = { shop: string; line: string; format: string; fixture: string };
type Trial = Setup & { id: string; date: string; substitute: string; result: string; note: string };
type Brief = {
  draft: string; verifiedSummary: string; status: string; generation: string;
  evidence: { exact: Trial[]; related: Trial[] };
};
type Outcome = { id: string; date: string; substitute: string; result: string; note: string };

const initial = { shop: 'meridian', line: 'P2', format: 'Carton 250', fixture: 'Guide G14' };
const labels: Record<string, string> = { pass: 'Passed', fail: 'Failed', revoked: 'Revoked' };
const shops: Record<string, string> = { meridian: 'Meridian Packaging', harbor: 'Harbor Packaging' };
type Session = { private: boolean; shop: { id: string; name: string } | null };

function freshOutcome(): Outcome {
  return { id: newTrialId(), date: new Date().toISOString(), substitute: '', result: 'pass', note: '' };
}

function Evidence({ trial, related }: { trial: Trial; related?: boolean }) {
  return <article className="evidence">
    <div className="row"><strong>{trial.substitute}</strong><span className={'result ' + trial.result}>{labels[trial.result]}</span></div>
    <p>{trial.note}</p>
    <small>{trial.id} · {trial.date.slice(0, 10)}{related && ' · ' + trial.line + ' / ' + trial.format}</small>
  </article>;
}

function Workspace({ session, onSignOut }: { session: Session; onSignOut: () => void }) {
  const [setup, setSetup] = useState(() => session.shop
    ? { shop: session.shop.id, line: '', format: '', fixture: '' }
    : initial);
  const [presets, setPresets] = useState<Setup[]>([]);
  const [presetIndex, setPresetIndex] = useState('');
  const [provider, setProvider] = useState('');
  const [baseline, setBaseline] = useState<Brief>();
  const [memory, setMemory] = useState<Brief>();
  const [outcome, setOutcome] = useState<Outcome>(freshOutcome);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [trialConflict, setTrialConflict] = useState(false);

  useEffect(() => {
    request<{ setups: Setup[]; provider: string }>('/api/setups')
      .then(data => { setPresets(data.setups); setProvider(data.provider); })
      .catch(() => setError('Could not connect to the ToolSwap server.'));
  }, []);

  function update(next: Setup, selectedPreset = '') {
    setSetup(next);
    setPresetIndex(selectedPreset);
    setBaseline(undefined);
    setMemory(undefined);
    setOutcome(freshOutcome());
    setTrialConflict(false);
    setError('');
    setNotice('');
  }

  async function compare(event: FormEvent) {
    event.preventDefault();
    setBusy('compare');
    setError('');
    setNotice('');
    try {
      const handover = request<Brief>('/api/briefs', 'POST', { ...setup, memory: 'on' });
      if (session.private) {
        setMemory(await handover);
      } else {
        const [off, on] = await Promise.all([
          request<Brief>('/api/briefs', 'POST', { ...setup, memory: 'off' }),
          handover,
        ]);
        setBaseline(off);
        setMemory(on);
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Comparison failed.');
    } finally {
      setBusy('');
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy('save');
    setError('');
    setNotice('');
    setTrialConflict(false);
    try {
      const { id, ...values } = outcome;
      await request('/api/trials/' + id, 'PUT', { ...setup, ...values });
      if (session.private) {
        setPresets(previous => [setup, ...previous.filter(item =>
          item.line !== setup.line || item.format !== setup.format || item.fixture !== setup.fixture,
        )].slice(0, 10));
        setPresetIndex('0');
      }
      setOutcome(freshOutcome());
      setMemory(undefined);
      setBaseline(undefined);
      setNotice('Trial saved. Generate a new handover to recall the updated history.');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Save failed.');
      setTrialConflict(failure instanceof RequestError && failure.status === 409);
    } finally {
      setBusy('');
    }
  }

  return <>
    <header><div className="brand"><span className="mark" aria-hidden="true">↔</span> ToolSwap</div><div className="row"><span className="provider">{session.shop?.name || (provider === 'hindsight' ? 'Hindsight Cloud' : provider === 'local' ? 'Local demo · Synthetic data' : 'Connecting')}</span>{session.private && <button type="button" disabled={!!busy} onClick={() => {
      request('/api/sign-out', 'POST').then(onSignOut).catch(() => setError('Sign-out failed. Try again.'));
    }}>Sign out</button>}</div></header>
    <main>
      <div className="intro"><p className="eyebrow">Shift operations</p><h1>Changeover handover</h1><p>See what the previous shift tried before repeating a fixture trial.</p></div>
      <form className="panel setup" onSubmit={compare}>
        <div className="row"><h2>Changeover setup</h2>{presets.length > 0 && <select aria-label={session.private ? 'Load a recent setup' : 'Load an example'} disabled={!!busy} value={presetIndex} onChange={event => update(presets[Number(event.target.value)], event.target.value)}>
          <option value="" disabled>{session.private ? 'Recent setups' : 'Load an example'}</option>
          {presets.map((item, index) => <option key={index} value={index}>{session.private ? item.line + ' / ' + item.format + ' / ' + item.fixture : shops[item.shop] + ' / ' + item.format}</option>)}
        </select>}</div>
        <fieldset className="fields" disabled={!!busy}>
          {!session.private && <label>Shop<select value={setup.shop} onChange={e => update({ ...setup, shop: e.target.value })}>{Object.entries(shops).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>}
          <label>Line<input required maxLength={30} value={setup.line} onChange={e => update({ ...setup, line: e.target.value })} /></label>
          <label>Packaging format<input required maxLength={70} value={setup.format} onChange={e => update({ ...setup, format: e.target.value })} /></label>
          <label>Unavailable fixture<input required maxLength={70} value={setup.fixture} onChange={e => update({ ...setup, fixture: e.target.value })} /></label>
        </fieldset>
        <button disabled={!!busy}>{busy === 'compare' ? 'Loading handover…' : session.private ? 'Generate handover' : 'Compare handovers →'}</button>
      </form>
      {error && <p role="alert" className="feedback problem">{error}</p>}
      {notice && <p role="status" className="feedback">{notice}</p>}
      <div role="status" className="visually-hidden">
        {busy === 'compare' ? 'Loading handover.' : memory ? 'Handover ready.' : ''}
      </div>
      <section className={session.private ? 'compare single' : 'compare'} aria-label="Handover" aria-busy={busy === 'compare'}>
        {!session.private && <article className="panel draft"><h2>Memory off</h2><p>{baseline?.draft || 'Run a comparison to see the handover without trial history.'}</p></article>}
        <article className="panel draft with-memory"><h2>{session.private ? 'Handover draft' : 'Memory on'}</h2>
          {memory?.generation !== 'skipped' && <p>{memory?.draft || 'Matching trial history and the drafted handover appear here.'}</p>}
          {memory?.generation === 'groq' && memory.evidence.exact.length > 0 && <small>Verified record. {memory.verifiedSummary}</small>}
          {memory?.status === 'unavailable' && <p role="status" className="problem">Trial history could not be checked. Retry the comparison.</p>}
          {memory?.status === 'partial' && <p role="status" className="problem">Some source records could not be loaded. Retry before relying on this handover.</p>}
          {memory?.status === 'awaiting-recall' && <p role="status" className="problem">The latest saved trial has not appeared in recall. Retry before using this handover.</p>}
          {memory?.generation === 'fallback' && <small>Model unavailable. Showing the evidence summary.</small>}
          {memory?.generation === 'rate-limited' && <small>Groq usage limit reached. Showing the evidence summary.</small>}
        </article>
      </section>
      <div className="bottom">
        <section className="panel"><h2>Trial evidence</h2>
          {memory?.evidence.exact.length ? memory.evidence.exact.map(trial => <Evidence key={trial.id} trial={trial}/>) : <p>{memory?.generation === 'skipped' ? 'Matching trial evidence is unavailable.' : memory ? 'No verified trial for this exact setup.' : 'Run a comparison to retrieve evidence.'}</p>}
          {!!memory?.evidence.related.length && <><h3>Related setups</h3>{memory.evidence.related.map(trial => <Evidence key={trial.id} trial={trial} related/>)}</>}
        </section>
        <form className="panel outcome" onSubmit={save}><h2>Record a verified trial</h2><p>Save a supervisor’s observation for the next shift.</p>
          <fieldset disabled={!!busy}><div className="outcome-fields">
            <label>Substitute<input required maxLength={70} value={outcome.substitute} placeholder="e.g. Guide G21" onChange={e => setOutcome({ ...outcome, substitute: e.target.value })}/></label>
            <label>Result<select value={outcome.result} onChange={e => setOutcome({ ...outcome, result: e.target.value })}>{Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
          </div>
          <label>Supervisor note<textarea required rows={3} maxLength={800} value={outcome.note} placeholder="What did you observe during the trial?" onChange={e => setOutcome({ ...outcome, note: e.target.value })}/></label>
          <button disabled={!!busy}>{busy === 'save' ? 'Saving…' : 'Save trial'}</button>
          {trialConflict && <button className="secondary" type="button" onClick={() => {
            setOutcome(previous => ({ ...freshOutcome(), substitute: previous.substitute, result: previous.result, note: previous.note }));
            setTrialConflict(false);
            setError('');
            setNotice('New trial started. Review the details before saving.');
          }}>Start a new trial</button>}</fieldset>
        </form>
      </div>
    </main>
  </>;
}

function App() {
  const [session, setSession] = useState<Session>();
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);

  useEffect(() => {
    request<Session>('/api/session').then(setSession).catch(() => setError('Could not connect to ToolSwap. Reload to retry.'));
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setPending(true);
    setError('');
    try {
      setSession(await request<Session>('/api/session', 'POST', Object.fromEntries(values)));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Sign-in failed.');
    } finally {
      setPending(false);
    }
  }

  if (!session) return <main><p role={error ? 'alert' : 'status'}>{error || 'Connecting to ToolSwap…'}</p></main>;
  if (!session.private || session.shop) {
    return <Workspace session={session} onSignOut={() => setSession({ private: true, shop: null })} />;
  }
  return <main className="signin"><h1>ToolSwap</h1>
    <form className="panel outcome" onSubmit={signIn}><h2>Sign in to your shop</h2>
      {error && <p role="alert" className="problem">{error}</p>}
      <fieldset disabled={pending}>
        <label>Shop ID<input name="shop" autoComplete="username" required maxLength={40} /></label>
        <label>Access key<input name="key" type="password" autoComplete="current-password" required minLength={32} maxLength={256} /></label>
        <button disabled={pending}>{pending ? 'Signing in…' : 'Sign in'}</button>
      </fieldset>
    </form>
  </main>;
}

createRoot(document.getElementById('root')!).render(<App />);
