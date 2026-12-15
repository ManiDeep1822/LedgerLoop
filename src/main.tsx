import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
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

async function request<T>(url: string, method = 'GET', body?: object): Promise<T> {
  const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
  const payload = await res.json();
  if (!res.ok) throw new Error(payload.error || 'Request failed.');
  return payload;
}

function freshOutcome(): Outcome {
  return { id: 'TS-' + crypto.randomUUID(), date: new Date().toISOString(), substitute: '', result: 'pass', note: '' };
}

function Evidence({ trial, related }: { trial: Trial; related?: boolean }) {
  return <article className="evidence">
    <div className="row"><strong>{trial.substitute}</strong><span className={'result ' + trial.result}>{labels[trial.result]}</span></div>
    <p>{trial.note}</p>
    <small>{trial.id} · {trial.date.slice(0, 10)}{related && ' · ' + trial.line + ' / ' + trial.format}</small>
  </article>;
}

function App() {
  const [setup, setSetup] = useState(initial);
  const [presets, setPresets] = useState<Setup[]>([]);
  const [provider, setProvider] = useState('');
  const [baseline, setBaseline] = useState<Brief>();
  const [memory, setMemory] = useState<Brief>();
  const [outcome, setOutcome] = useState<Outcome>(freshOutcome);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    request<{ setups: Setup[]; provider: string }>('/api/setups')
      .then(data => { setPresets(data.setups); setProvider(data.provider); })
      .catch(() => setError('Could not connect to the ToolSwap server.'));
  }, []);

  function update(next: Setup) {
    setSetup(next);
    setBaseline(undefined);
    setMemory(undefined);
    setOutcome(freshOutcome());
    setError('');
    setNotice('');
  }

  async function compare(event: FormEvent) {
    event.preventDefault();
    setBusy('compare');
    setError('');
    try {
      const [off, on] = await Promise.all(
        ['off', 'on'].map(mode => request<Brief>('/api/briefs', 'POST', { ...setup, memory: mode })),
      );
      setBaseline(off);
      setMemory(on);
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
    try {
      const { id, ...values } = outcome;
      await request('/api/trials/' + id, 'PUT', { ...setup, ...values });
      setOutcome(freshOutcome());
      setMemory(undefined);
      setBaseline(undefined);
      setNotice('Trial saved. Compare handovers again to recall the updated history.');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Save failed.');
    } finally {
      setBusy('');
    }
  }

  return <>
    <header><div className="brand"><span className="mark" aria-hidden="true">↔</span> ToolSwap</div><span className="provider">{provider === 'hindsight' ? 'Hindsight Cloud' : provider === 'local' ? 'Local demo · Synthetic data' : 'Connecting'}</span></header>
    <main>
      <div className="intro"><p className="eyebrow">Shift operations</p><h1>Changeover handover</h1><p>See what the previous shift tried before repeating a fixture trial.</p></div>
      <form className="panel setup" onSubmit={compare}>
        <div className="row"><h2>Changeover setup</h2><select aria-label="Load an example" disabled={!!busy} value="" onChange={event => update(presets[Number(event.target.value)])}>
          <option value="" disabled>Load an example</option>
          {presets.map((item, index) => <option key={index} value={index}>{shops[item.shop]} / {item.format}</option>)}
        </select></div>
        <fieldset className="fields" disabled={!!busy}>
          <label>Shop<select value={setup.shop} onChange={e => update({ ...setup, shop: e.target.value })}>{Object.entries(shops).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
          <label>Line<input required maxLength={30} value={setup.line} onChange={e => update({ ...setup, line: e.target.value })} /></label>
          <label>Packaging format<input required maxLength={70} value={setup.format} onChange={e => update({ ...setup, format: e.target.value })} /></label>
          <label>Unavailable fixture<input required maxLength={70} value={setup.fixture} onChange={e => update({ ...setup, fixture: e.target.value })} /></label>
        </fieldset>
        <button disabled={!!busy}>{busy === 'compare' ? 'Comparing…' : 'Compare handovers →'}</button>
      </form>
      {error && <p role="alert" className="feedback problem">{error}</p>}
      {notice && <p role="status" className="feedback">{notice}</p>}
      <div role="status" className="visually-hidden">
        {busy === 'compare' ? 'Comparing handovers.' : baseline && memory ? 'Handover comparison ready.' : ''}
      </div>
      <section className="compare" aria-label="Handover comparison" aria-busy={busy === 'compare'}>
        <article className="panel draft"><h2>Memory off</h2><p>{baseline?.draft || 'Run a comparison to see the handover without trial history.'}</p></article>
        <article className="panel draft with-memory"><h2>Memory on</h2><p>{memory?.draft || 'Matching trial history and the drafted handover appear here.'}</p>
          {memory?.generation === 'groq' && memory.evidence.exact.length > 0 && <small>Verified record. {memory.verifiedSummary}</small>}
          {memory?.status === 'unavailable' && <p role="status" className="problem">Trial history could not be checked. Retry the comparison.</p>}
          {memory?.generation === 'fallback' && <small>Model unavailable. Showing the evidence summary.</small>}
        </article>
      </section>
      <div className="bottom">
        <section className="panel"><h2>Trial evidence</h2>
          {memory?.evidence.exact.length ? memory.evidence.exact.map(trial => <Evidence key={trial.id} trial={trial}/>) : <p>{memory?.status === 'unavailable' ? 'Trial evidence is unavailable.' : memory ? 'No verified trial for this exact setup.' : 'Run a comparison to retrieve evidence.'}</p>}
          {!!memory?.evidence.related.length && <><h3>Related setups</h3>{memory.evidence.related.map(trial => <Evidence key={trial.id} trial={trial} related/>)}</>}
        </section>
        <form className="panel outcome" onSubmit={save}><h2>Record a verified trial</h2><p>Save a supervisor’s observation for the next shift.</p>
          <fieldset disabled={!!busy}><div className="outcome-fields">
            <label>Substitute<input required maxLength={70} value={outcome.substitute} placeholder="e.g. Guide G21" onChange={e => setOutcome({ ...outcome, substitute: e.target.value })}/></label>
            <label>Result<select value={outcome.result} onChange={e => setOutcome({ ...outcome, result: e.target.value })}>{Object.entries(labels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
          </div>
          <label>Supervisor note<textarea required rows={3} maxLength={800} value={outcome.note} placeholder="What did you observe during the trial?" onChange={e => setOutcome({ ...outcome, note: e.target.value })}/></label>
          <button disabled={!!busy}>{busy === 'save' ? 'Saving…' : 'Save trial'}</button></fieldset>
        </form>
      </div>
    </main>
  </>;
}

createRoot(document.getElementById('root')!).render(<App />);
