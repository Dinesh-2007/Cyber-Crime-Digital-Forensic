// Explicit-state property checker for CyberTrace AI provenance & evaluation state machine.
// Engine derived from 100x skills/100x/assets/property-checker.mjs.
const num = (value, fallback) => (value === undefined ? fallback : Number(value));
const MAX_STATES = num(process.env.MAX_STATES, 200000);
const MAX_DEPTH = num(process.env.MAX_DEPTH, Infinity);

const SEEDED_DEFECT = process.env.SEEDED_DEFECT || '';

// ---- Model implementation (state transitions matching apps/api/app/services/pipeline.py, analysis.py, reports.py, evaluation.py) ----
function uploadValid(state) {
  if (state.evidenceStatus !== 'NONE') throw new Error('evidence already uploaded');
  return { ...state, evidenceStatus: 'QUEUED' };
}

function startJob(state) {
  if (state.evidenceStatus !== 'QUEUED') throw new Error('only QUEUED evidence starts');
  return { ...state, evidenceStatus: 'PROCESSING' };
}

function completeJob(state, outcome) {
  if (state.evidenceStatus !== 'PROCESSING') throw new Error('only PROCESSING evidence completes');
  if (outcome === 'failed') {
    return {
      ...state,
      evidenceStatus: 'FAILED',
      chunks: 0,
      entities: 0,
      edges: 0,
      findingStatus: 'NONE',
    };
  }
  if (outcome === 'single_entity') {
    const edges = SEEDED_DEFECT === 'invented_edge' ? 1 : 0;
    return {
      ...state,
      evidenceStatus: 'PROCESSED',
      chunks: 1,
      entities: 1,
      edges,
      findingStatus: 'NONE',
    };
  }
  if (outcome === 'with_cooccur') {
    return {
      ...state,
      evidenceStatus: 'PROCESSED',
      chunks: 1,
      entities: 2,
      edges: 1,
      findingStatus: state.findingStatus === 'NONE' ? 'NEW' : state.findingStatus,
    };
  }
  throw new Error('unknown outcome');
}

function retryJob(state) {
  if (state.evidenceStatus !== 'FAILED') throw new Error('only FAILED evidence retries');
  return { ...state, evidenceStatus: 'QUEUED' };
}

function reviewFinding(state, nextStatus) {
  if (state.findingStatus === 'NONE') throw new Error('no finding to review');
  if (!['CONFIRMED', 'DISMISSED', 'OPEN'].includes(nextStatus)) throw new Error('invalid review status');
  return { ...state, findingStatus: nextStatus };
}

function generateReport(state) {
  if (state.evidenceStatus !== 'PROCESSED') throw new Error('cannot generate report before processing');
  if (state.reportCount >= 2) throw new Error('bounded report count reached');
  const reportHasFinding = SEEDED_DEFECT === 'untraceable_report' ? true : state.findingStatus !== 'NONE';
  return {
    ...state,
    reportCount: state.reportCount + 1,
    reportHasFinding,
  };
}

function runEvaluation(state) {
  if (state.evidenceStatus !== 'PROCESSED') throw new Error('cannot evaluate before processing');
  if (state.evaluated) throw new Error('already evaluated in this model');
  return { ...state, evaluated: true };
}

const settled = (s) => s.evidenceStatus === 'PROCESSED' && s.evaluated && s.reportCount >= 1;

const model = {
  name: 'CyberTrace evidence provenance & evaluation workflow',
  assumptions: [
    'single case with one evidence slot (0..1 files) and up to 2 report snapshots',
    'sequential worker execution without concurrent race conditions',
    'strong fairness: every enabled job or review step is eventually taken',
  ],
  init: () => ({
    evidenceStatus: 'NONE',
    chunks: 0,
    entities: 0,
    edges: 0,
    findingStatus: 'NONE',
    reportCount: 0,
    reportHasFinding: false,
    evaluated: false,
  }),
  terminal: settled,
  actions: [
    {
      name: 'uploadValid',
      pre: (s) => s.evidenceStatus === 'NONE',
      apply: uploadValid,
      post: (_b, after) => after.evidenceStatus === 'QUEUED' || 'valid upload must enter QUEUED',
    },
    {
      name: 'startJob',
      pre: (s) => s.evidenceStatus === 'QUEUED',
      apply: startJob,
      post: (_b, after) => after.evidenceStatus === 'PROCESSING' || 'starting job must enter PROCESSING',
    },
    {
      name: 'completeJob',
      params: () => ['with_cooccur', 'single_entity', 'failed'],
      pre: (s) => s.evidenceStatus === 'PROCESSING',
      apply: completeJob,
      post: (_b, after, outcome) => {
        if (outcome === 'failed') return after.evidenceStatus === 'FAILED' || 'failed outcome must set FAILED';
        return (after.evidenceStatus === 'PROCESSED' && after.chunks > 0) || 'processed outcome must persist chunks';
      },
    },
    {
      name: 'retryJob',
      pre: (s) => s.evidenceStatus === 'FAILED',
      apply: retryJob,
      post: (_b, after) => after.evidenceStatus === 'QUEUED' || 'retry must queue evidence again',
    },
    {
      name: 'reviewFinding',
      params: () => ['CONFIRMED', 'DISMISSED', 'OPEN'],
      pre: (s) => s.findingStatus !== 'NONE',
      apply: reviewFinding,
      post: (before, after, status) =>
        (after.findingStatus === status && after.reportCount === before.reportCount) ||
        'review must update status without altering reports',
    },
    {
      name: 'generateReport',
      pre: (s) => s.evidenceStatus === 'PROCESSED' && s.reportCount < 2,
      apply: generateReport,
      post: (before, after) => after.reportCount === before.reportCount + 1 || 'report version must increment',
    },
    {
      name: 'runEvaluation',
      pre: (s) => s.evidenceStatus === 'PROCESSED' && !s.evaluated,
      apply: runEvaluation,
      post: (_b, after) => after.evaluated === true || 'evaluation must record evaluated=true',
    },
  ],
  invariants: [
    {
      name: 'edges-require-cooccurrence',
      holds: (s) => s.edges === 0 || (s.chunks > 0 && s.entities >= 2) || 'relationship edge emitted without >=2 entities in a chunk',
    },
    {
      name: 'finding-requires-processed-evidence',
      holds: (s) => s.findingStatus === 'NONE' || (s.evidenceStatus === 'PROCESSED' && s.chunks > 0) || 'finding exists without processed chunks',
    },
    {
      name: 'report-findings-traceable',
      holds: (s) => !s.reportHasFinding || (s.chunks > 0 && s.findingStatus !== 'NONE') || 'report claims findings without persisted support',
    },
    {
      name: 'no-derived-data-before-processing',
      holds: (s) => s.evidenceStatus === 'PROCESSED' || (s.chunks === 0 && s.entities === 0 && s.edges === 0 && s.findingStatus === 'NONE') || 'derived data persisted before PROCESSED',
    },
  ],
  liveness: [
    {
      name: 'queued-evidence-reaches-terminal-processing-state',
      from: (s) => s.evidenceStatus === 'QUEUED' || s.evidenceStatus === 'PROCESSING',
      to: (s) => s.evidenceStatus === 'PROCESSED' || s.evidenceStatus === 'FAILED',
    },
    {
      name: 'processed-case-reaches-report-and-evaluation',
      from: (s) => s.evidenceStatus === 'PROCESSED',
      to: settled,
    },
  ],
};

// ---- ENGINE ----
const canon = (value) => JSON.stringify(value, (key, item) => (item && typeof item === 'object' && !Array.isArray(item)
  ? Object.fromEntries(Object.keys(item).sort().map((name) => [name, item[name]]))
  : item));
const say = (value) => { const text = JSON.stringify(value); return text.length > 150 ? `${text.slice(0, 147)}...` : text; };
const labelOf = (action, param) => (param === undefined ? action.name : `${action.name}(${JSON.stringify(param)})`);
const verdict = (value) => (value === true || value === undefined ? null : typeof value === 'string' ? value : 'it is false');

const keys = [];
const states = [];
const depths = [];
const out = [];
const parent = [];
const open = [];
const seen = new Map();
let truncated = false;
let transitions = 0;

const results = new Map();
const register = (name) => { if (!results.has(name)) results.set(name, { ok: true, more: 0, count: 0 }); return results.get(name); };
function fail(name, message, at, extra) {
  const entry = register(name);
  if (!entry.ok) { entry.more += 1; return; }
  entry.ok = false;
  entry.message = message;
  entry.labels = at === null ? [] : [...pathTo(at), ...(extra ? [extra] : [])];
  entry.at = at;
}
const pathTo = (index) => { const labels = []; for (let at = index; parent[at]; at = parent[at][0]) labels.unshift(parent[at][1]); return labels; };

function discover(state, from, label) {
  const key = canon(state);
  const known = seen.get(key);
  if (known !== undefined) return known;
  if (states.length >= MAX_STATES) { truncated = true; return -1; }
  const index = states.length;
  seen.set(key, index);
  keys.push(key);
  states.push(state);
  depths.push(from === null ? 0 : depths[from] + 1);
  out.push([]);
  open.push(false);
  parent.push(from === null ? null : [from, label]);
  return index;
}

const initial = model.init();
for (const state of Array.isArray(initial) ? initial : [initial]) discover(state, null, null);
for (const invariant of model.invariants ?? []) register('inv:' + invariant.name);
for (const action of model.actions) { register('guard:' + action.name); register('post:' + action.name); }
register('pure');
register('deadlock');
register('coverage');
const fired = new Set();
const terminal = model.terminal ?? (() => false);

for (let i = 0; i < states.length; i += 1) {
  const state = states[i];
  for (const invariant of model.invariants ?? []) {
    const entry = register('inv:' + invariant.name);
    entry.count += 1;
    const bad = verdict(invariant.holds(state));
    if (bad) fail('inv:' + invariant.name, bad, i);
  }
  if (depths[i] >= MAX_DEPTH) { open[i] = true; truncated = true; continue; }
  let enabledCount = 0;
  for (const action of model.actions) {
    const guard = register('guard:' + action.name);
    for (const param of action.params ? action.params(state) : [undefined]) {
      const label = labelOf(action, param);
      if (action.pre(state, param)) {
        enabledCount += 1;
        let next;
        try {
          next = action.apply(state, param);
        } catch (error) {
          fail('guard:' + action.name, 'the model allows ' + label + ' but the implementation refused it: ' + error.message, i, label);
          continue;
        }
        guard.count += 1;
        if (canon(state) !== keys[i]) {
          fail('pure', label + ' changed the state it was given. Return a new state and leave the old one alone', i, label);
          states[i] = JSON.parse(keys[i]);
        }
        fired.add(action.name);
        const post = register('post:' + action.name);
        post.count += 1;
        const bad = action.post ? verdict(action.post(state, next, param)) : null;
        if (bad) fail('post:' + action.name, bad, i, label);
        const target = discover(next, i, label);
        transitions += 1;
        if (target === -1) open[i] = true;
        else out[i].push([label, target]);
      } else if (action.refuses !== false) {
        let applied = null;
        try {
          applied = action.apply(state, param);
        } catch {
          guard.count += 1;
          continue;
        }
        if (canon(applied) === keys[i]) guard.count += 1;
        else {
          fail('guard:' + action.name, 'the model forbids ' + label + ' but the implementation accepted it and changed the state to ' + say(applied), i, label);
          const target = discover(applied, i, '!' + label);
          transitions += 1;
          if (target === -1) open[i] = true;
          else out[i].push(['!' + label, target]);
        }
      }
    }
  }
  if (enabledCount === 0 && !terminal(state)) fail('deadlock', 'no step is possible and the model does not call this a stopping point', i);
}

const exhaustive = !truncated;
const never = model.actions.filter((action) => !fired.has(action.name) && action.optional !== true).map((action) => action.name);
if (never.length && exhaustive) fail('coverage', 'these steps were never possible in any reachable state: ' + never.join(', ') + '. Check the model, or mark one optional', null);

function components(allowed) {
  const index = new Array(states.length).fill(-1);
  const low = new Array(states.length).fill(0);
  const onStack = new Array(states.length).fill(false);
  const comp = new Array(states.length).fill(-1);
  const stack = [];
  const comps = [];
  let counter = 0;
  for (let root = 0; root < states.length; root += 1) {
    if (!allowed(root) || index[root] !== -1) continue;
    index[root] = low[root] = counter; counter += 1;
    stack.push(root);
    onStack[root] = true;
    const work = [[root, 0]];
    while (work.length) {
      const frame = work[work.length - 1];
      const v = frame[0];
      if (frame[1] < out[v].length) {
        const w = out[v][frame[1]][1];
        frame[1] += 1;
        if (!allowed(w)) continue;
        if (index[w] === -1) {
          index[w] = low[w] = counter; counter += 1;
          stack.push(w);
          onStack[w] = true;
          work.push([w, 0]);
        } else if (onStack[w]) low[v] = Math.min(low[v], index[w]);
      } else {
        work.pop();
        if (work.length) { const u = work[work.length - 1][0]; low[u] = Math.min(low[u], low[v]); }
        if (low[v] === index[v]) {
          const members = [];
          let w;
          do { w = stack.pop(); onStack[w] = false; comp[w] = comps.length; members.push(w); } while (w !== v);
          comps.push(members);
        }
      }
    }
  }
  return { comp, comps };
}

const reverse = states.map(() => []);
states.forEach((_, i) => { for (const [, j] of out[i]) if (j >= 0) reverse[j].push(i); });
let fullGraph = null;

function checkLiveness(property) {
  const name = 'live:' + property.name;
  const entry = register(name);
  if (!exhaustive) { entry.ok = false; entry.message = 'not decided.'; entry.labels = []; entry.at = null; return; }
  const goal = states.map((state) => Boolean(property.to(state)));
  const starts = states.map((state, i) => !goal[i] && Boolean(property.from(state)));
  const count = states.filter((state) => property.from(state)).length;
  entry.count = count;
  if (count === 0) { entry.ok = false; entry.message = 'vacuous.'; entry.labels = []; entry.at = null; return; }
  const seeds = new Set();
  if ((property.fairness ?? 'strong') === 'strong') {
    fullGraph ??= components(() => true);
    fullGraph.comps.forEach((members, id) => {
      const closed = members.every((v) => out[v].every(([, w]) => fullGraph.comp[w] === id));
      if (closed && members.every((v) => !goal[v])) for (const v of members) seeds.add(v);
    });
  }
  const doomed = new Set(seeds);
  const queue = [...seeds];
  while (queue.length) {
    const v = queue.shift();
    for (const u of reverse[v]) if (!goal[u] && !doomed.has(u)) { doomed.add(u); queue.push(u); }
  }
  const bad = starts.findIndex((isStart, i) => isStart && doomed.has(i));
  if (bad === -1) return;
  entry.ok = false;
  entry.message = 'from ' + say(states[bad]) + ' the run can stay away from to forever';
  entry.labels = pathTo(bad);
  entry.at = bad;
}
for (const property of model.liveness ?? []) checkLiveness(property);

const level = exhaustive ? 'exhaustive' : 'bounded';
const deepest = depths.reduce((most, depth) => Math.max(most, depth), 0);
const describe = (name, entry) => {
  if (!entry.ok) {
    const trace = entry.labels?.length ? ' Steps: ' + entry.labels.join(', ') + '.' : '';
    const more = entry.more ? ' (and ' + entry.more + ' more)' : '';
    return entry.message + more + '.' + trace;
  }
  if (name.startsWith('inv:')) return entry.count + ' states checked, ' + level;
  if (name.startsWith('guard:')) return entry.count + ' enabled and refused cases agree with the implementation, ' + level;
  if (name.startsWith('post:')) return entry.count + ' transitions checked, ' + level;
  if (name === 'pure') return 'no apply changed its input';
  if (name === 'deadlock') return 'every state has a step or is a stopping point, ' + level;
  if (name === 'coverage') return 'every step was possible somewhere, ' + fired.size + ' of ' + model.actions.length;
  if (name.startsWith('live:')) return 'holds from ' + entry.count + ' states under strong fairness, exhaustive';
  return 'ok';
};
const checks = [...results].map(([name, entry]) => ({ name, ok: entry.ok, level, detail: describe(name, entry) }));

console.log('Model ' + model.name + '. ' + states.length + ' states, ' + transitions + ' transitions, deepest path ' + deepest + '.');
console.log(exhaustive
  ? 'Exhaustive. Every reachable state was visited, so a pass is a proof for this model and these bounds.'
  : 'BOUNDED. The exploration stopped at ' + MAX_STATES + ' states or depth ' + MAX_DEPTH + '.');
for (const line of model.assumptions ?? []) console.log('  assumes ' + line);
for (const check of checks) console.log((check.ok ? 'pass' : 'FAIL') + '  ' + check.name + '. ' + check.detail);
process.exitCode = checks.every((check) => check.ok) ? 0 : 1;
