import { Fragment, useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { request, requestAll } from './api'
import { Button } from './components/ui/button'

type Installed = { component_id: string; name: string; instance_key: string; versions: string[]; observed_at: string; sources: string[] }
export type Place = { customer: string; project: string; environment: string; asset_key: string; internal?: boolean; delivery?: string | null }
type Row = Place & { id: string; internal: boolean; delivery: string | null; note: string | null; components: Installed[] }
type Cell = { row: Row; item: Installed }
export type Action = Place & {
  id: string; component: string; advisory: string; before_version: string; target_version: string | null
  assignee: string | null; due_on: string | null; state: string; note: string | null
  applied_version: string | null; worker: string | null; closed_at: string | null
}
type Change = Place & {
  id: string; component: string; before_version: string; after_version: string
  reason: string; worker: string; verification: string; changed_at: string
}

export const states: Record<string, string> = {
  open: '조치 필요', in_progress: '조치 중', verifying: '정보 갱신 대기', on_hold: '보류', done: '조치 완료', not_affected: '비대상',
}
const closed = new Set(['done', 'not_affected'])
const columnOrder = ['OS', 'JDK', 'Tomcat', 'Jenkins', 'DB', 'Scouter']
export const input = 'w-full rounded-md border border-slate-300 bg-white px-2 py-1.5'
const day = (value: string) => new Date(value).toLocaleDateString('sv-SE')
const matches = (query: string, ...values: (string | null)[]) =>
  query.toLowerCase().split(/\s+/).every(word => values.some(value => value?.toLowerCase().includes(word)))
// Our own services (유니포스트) stay together at the top, then environment IDs in order.
const byPlace = (a: Place, b: Place) => Number(!a.internal) - Number(!b.internal)
  || a.asset_key.localeCompare(b.asset_key, 'ko', { numeric: true })
  || [a.customer, a.project, a.environment].join().localeCompare([b.customer, b.project, b.environment].join(), 'ko')
type Owned = { customer: string; project: string; internal?: boolean; delivery?: string | null }
export const owner = (place: Owned) => place.internal ? '유니포스트' : place.customer
// Imported service names repeat the customer and use local spellings ("A사 flow 젠킨스"); show the product only.
export const product = (place: Owned) => {
  const name = place.project.startsWith(place.customer) ? place.project.slice(place.customer.length).trim() : place.project
  return name.replace(/^(유니\s*)?flow\b/i, 'UniFLOW').replace(/^UniFLOW 젠킨스/, '젠킨스').replace('젠킨스', 'Jenkins')
    .replace(/^UniFLOW 패키지 \((.+)\)$/, 'UniFLOW 설치 패키지 · $1') || place.project
}
export const service = (place: Owned) => `${owner(place)} ${product(place)}`
export const env = (name: string) => name === '운영' ? <strong>{name}</strong> : name
export const OwnerCell = ({ place }: { place: Owned }) => <td className="wrap">{owner(place)}</td>
// "UniFLOW / SaaS": how the service is delivered follows its name.
export const ProductCell = ({ place, title }: { place: Owned; title?: string }) => <td className="wrap" title={title}>
  {product(place)}{place.delivery && <span className="text-slate-500"> / {place.delivery.replace(/형$/, '')}</span>}</td>
export const text = (form: FormData, name: string) => String(form.get(name) ?? '').trim()

export function useLoad<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    load(AbortSignal.any([controller.signal, AbortSignal.timeout(12_000)])).then(
      value => { if (!controller.signal.aborted) { setData(value); setError('') } },
      (reason: Error) => {
        if (!controller.signal.aborted) {
          setError(reason.name === 'TimeoutError' ? '조회 시간이 초과됐습니다. 새로고침해 주세요.' : reason.message)
        }
      },
    )
    return () => controller.abort()
  }, [load, revision])
  return { data, error, reload: useCallback(() => setRevision(value => value + 1), []) }
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="grid gap-1 text-sm">{label}{children}</label>
}

export function FormDialog({ title, children, submitLabel, onSubmit, onClose }: {
  title: string; children: ReactNode; submitLabel: string
  onSubmit: (form: FormData) => Promise<unknown>; onClose: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { dialog.current?.showModal() }, [])
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try { await onSubmit(new FormData(event.currentTarget)); onClose() }
    catch (reason) { setError((reason as Error).message); setBusy(false) }
  }
  return <dialog ref={dialog} className="ledger-dialog" aria-label={title} onClose={onClose}>
    <form className="grid gap-3" onSubmit={submit}>
      <h2>{title}</h2>
      {children}
      {error && <p role="alert">{error}</p>}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" onClick={onClose}>취소</Button>
        <Button type="submit" disabled={busy}>{submitLabel}</Button>
      </div>
    </form>
  </dialog>
}

const WorkerField = () =>
  <Field label="작업자"><input className={input} name="worker" required maxLength={200} /></Field>
const VerificationField = () => <Field label="검증 결과">
  <input className={input} name="verification" required maxLength={500} placeholder="예: java -version 확인, 기동 정상" />
</Field>

const loadLedger = (signal: AbortSignal) => requestAll<Row>('ledger', signal)

// The newest record across the row's components: when the environment was last confirmed, and on what basis.
function Checked({ row }: { row: Row }) {
  const latest = [...row.components].sort((a, b) => b.observed_at.localeCompare(a.observed_at))[0]
  if (!latest) return '-'
  const sources = [...new Set(row.components.filter(item => day(item.observed_at) === day(latest.observed_at))
    .flatMap(item => item.sources))]
  return <span title={sources.join(', ')}>{day(latest.observed_at)}</span>
}

export function EnvironmentTable() {
  const { data, error, reload } = useLoad(loadLedger)
  const [query, setQuery] = useState('')
  const [owner, setOwner] = useState('')
  const [editing, setEditing] = useState<Cell | null>(null)
  const all = (data ?? []).filter(row => row.components.length).sort(byPlace)
  // PKG-* rows are the zip packages we ship to customers, not running services.
  const packages = all.filter(row => row.asset_key.startsWith('PKG-'))
  const rows = all.filter(row => !row.asset_key.startsWith('PKG-'))
  const rank = (name: string) => (columnOrder.indexOf(name) + 1) || columnOrder.length + 1
  const namesOf = (list: Row[]) => [...new Set(list.flatMap(row => row.components.map(item => item.name)))]
    .sort((a, b) => rank(a) - rank(b) || a.localeCompare(b, 'ko'))
  const names = namesOf(rows)
  // The package name already says Windows or Linux, so its OS column adds nothing.
  const packageNames = namesOf(packages).filter(name => name !== 'OS')
  const versions = (row: Row, columns: string[]) => columns.map(name => <td key={name}>
    {row.components.filter(item => item.name === name).map(item => (
      <button className={item.versions.join() === '해당 없음' ? 'version-cell absent' : 'version-cell'} key={`${item.component_id}:${item.instance_key}`} type="button"
        title={`${day(item.observed_at)} 확인`} onClick={() => setEditing({ row, item })}>
        {item.versions.join(' / ')}{item.versions.length > 1 && ' (확인 필요)'}
      </button>
    ))}
  </td>)
  const shown = rows.filter(row => (!owner || (owner === 'internal') === row.internal)
    && matches(query, row.asset_key, row.customer, row.project, row.environment, row.delivery, row.note,
    ...row.components.flatMap(item => [item.name, ...item.versions])))

  return <section className="grid gap-3" aria-labelledby="environments">
    <div className="flex flex-wrap items-end justify-between gap-2">
      <div><h2 id="environments">서비스별 버전 현황{data && ` (${shown.length})`}</h2><p className="text-sm">버전을 누르면 변경 내용을 기록할 수 있습니다.</p></div>
      <div className="flex flex-wrap gap-2">
      <select className="rounded-md border border-slate-300 bg-white px-2 py-1.5" aria-label="구분" value={owner}
        onChange={event => setOwner(event.target.value)}>
        <option value="">전체</option><option value="customer">고객사</option><option value="internal">유니포스트</option>
      </select>
      <input className="rounded-md border border-slate-300 px-2 py-1.5" type="search" aria-label="환경 검색"
        placeholder="고객사·서비스·버전 검색" value={query} onChange={event => setQuery(event.target.value)} />
      </div>
    </div>
    {error && <p role="alert">{error}</p>}
    {!data && !error && <p role="status">환경 목록을 불러오는 중입니다.</p>}
    {data && !shown.length && <p>표시할 환경이 없습니다.</p>}
    {!!shown.length && <div className="overflow-x-auto"><table className="ledger-table">
      <thead><tr>{['ID', '고객', '서비스', '환경', ...names, '최종 확인'].map(name => <th key={name} scope="col">{name}</th>)}</tr></thead>
      <tbody>{shown.map(row => <Fragment key={row.id}><tr>
        <td>{row.asset_key}</td><OwnerCell place={row} />
        <ProductCell place={row} title={row.note ?? undefined} /><td>{env(row.environment)}</td>
        {versions(row, names)}
        <td><Checked row={row} /></td>
      </tr>
      </Fragment>)}</tbody>
    </table></div>}
    {!!packages.length && <>
      <h2 id="packages" className="mt-4">설치 패키지 ({packages.length})</h2>
      <p className="-mt-2 text-sm">고객사에 설치할 때 쓰는 zip에 들어 있는 버전입니다. 취약점 판정과 조치도 서비스와 같이 적용됩니다.</p>
      <div className="overflow-x-auto"><table className="ledger-table">
        <thead><tr>{['ID', '패키지', ...packageNames, '최종 확인'].map(name => <th key={name} scope="col">{name}</th>)}</tr></thead>
        <tbody>{packages.map(row => <tr key={row.id}>
          <td>{row.asset_key}</td><td className="wrap" title={row.note ?? undefined}>{product(row)}</td>
          {versions(row, packageNames)}<td><Checked row={row} /></td>
        </tr>)}</tbody>
      </table></div>
    </>}
    {editing && <FormDialog title={`${editing.item.name} 버전 변경`} submitLabel="변경 기록" onClose={() => setEditing(null)}
      onSubmit={async form => {
        await request('version-changes', { method: 'POST', body: JSON.stringify({
          asset_id: editing.row.id, component_id: editing.item.component_id, instance_key: editing.item.instance_key,
          version: text(form, 'version'), reason: text(form, 'reason'),
          worker: text(form, 'worker'), verification: text(form, 'verification'),
        }) })
        reload()
      }}>
      <p>{service(editing.row)} · {editing.row.environment}<br />현재 {editing.item.versions.join(' / ')}</p>
      <Field label="바뀐 버전"><input className={input} name="version" required maxLength={200} /></Field>
      <Field label="사유"><input className={input} name="reason" required maxLength={500} /></Field>
      <WorkerField /><VerificationField />
    </FormDialog>}
  </section>
}

const loadActions = async (signal: AbortSignal) => {
  const [actions, rows, changes] = await Promise.all([
    requestAll<Action>('actions', signal), requestAll<Row>('ledger', signal),
    requestAll<Change>('version-changes', signal),
  ])
  return { actions, rows, changes }
}

function RegisterActions({ rows, onClose, onSaved }: { rows: Row[]; onClose: () => void; onSaved: () => void }) {
  const cells: Cell[] = [...rows].sort(byPlace).flatMap(row => row.components.map(item => ({ row, item })))
  const names = [...new Set(cells.map(cell => cell.item.name))].sort((a, b) => a.localeCompare(b, 'ko'))
  const [name, setName] = useState(names.includes('JDK') ? 'JDK' : names[0] ?? '')
  const options = cells.filter(cell => cell.item.name === name)
  return <FormDialog title="취약점 조치 등록" submitLabel="등록" onClose={onClose} onSubmit={async form => {
    const targets = form.getAll('target').map(index => options[Number(index)]).map(({ row, item }) => ({
      asset_id: row.id, component_id: item.component_id, instance_key: item.instance_key,
    }))
    if (!targets.length) throw new Error('대상 환경을 한 곳 이상 선택하세요.')
    await request('actions', { method: 'POST', body: JSON.stringify({
      advisory: text(form, 'advisory'), target_version: text(form, 'target_version') || null,
      assignee: text(form, 'assignee') || null, due_on: text(form, 'due_on') || null, targets,
    }) })
    onSaved()
  }}>
    <Field label="취약점 번호"><input className={input} name="advisory" required maxLength={100} placeholder="CVE-2026-0000" /></Field>
    <Field label="구성요소"><select className={input} value={name} onChange={event => setName(event.target.value)}>
      {names.map(value => <option key={value}>{value}</option>)}
    </select></Field>
    <fieldset className="target-list" key={name}>
      <legend className="text-sm">대상 환경</legend>
      {options.map(({ row, item }, index) => <label key={`${row.id}:${item.component_id}:${item.instance_key}`}>
        <input type="checkbox" name="target" value={index} />
        <span>{service(row)} · {row.environment}</span><span>{item.versions.join(' / ')}</span>
      </label>)}
    </fieldset>
    <Field label="조치 버전"><input className={input} name="target_version" maxLength={200} /></Field>
    <div className="grid grid-cols-2 gap-3">
      <Field label="담당자"><input className={input} name="assignee" maxLength={200} /></Field>
      <Field label="조치 예정일"><input className={input} name="due_on" type="date" /></Field>
    </div>
  </FormDialog>
}

function ActionTarget({ action }: { action: Action }) {
  return <p>{action.asset_key} · {service(action)} · {action.environment}<br />{action.component} {action.before_version}</p>
}

type Editing = { kind: 'register' } | { kind: 'work' | 'verify' | 'state'; action: Action } | null

export function Actions() {
  const { data, error, reload } = useLoad(loadActions)
  const [editing, setEditing] = useState<Editing>(null)
  const [openOnly, setOpenOnly] = useState(false)
  const close = () => setEditing(null)
  const actions = data?.actions ?? []
  const summary = new Map<string, Record<string, number>>()
  for (const action of actions) {
    const counts = summary.get(action.advisory) ?? {}
    counts[action.state] = (counts[action.state] ?? 0) + 1
    summary.set(action.advisory, counts)
  }
  const shown = actions.filter(action => !openOnly || !closed.has(action.state)).sort((a, b) =>
    Number(closed.has(a.state)) - Number(closed.has(b.state)) || a.advisory.localeCompare(b.advisory)
    || byPlace(a, b))

  return <>
    <section className="grid gap-3" aria-labelledby="summary">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="summary">취약점별 현황</h2>
        <Button disabled={!data} onClick={() => setEditing({ kind: 'register' })}>조치 등록</Button>
      </div>
      <ol className="action-steps" aria-label="처리 순서">
        <li>조치 등록</li><li>작업 완료</li><li>정보 갱신 (실제 버전 확인)</li><li>조치 완료</li>
      </ol>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">조치 현황을 불러오는 중입니다.</p>}
      {data && !actions.length && <p>등록된 조치가 없습니다.</p>}
      {!!summary.size && <div className="overflow-x-auto"><table className="ledger-table">
        <thead><tr><th scope="col">취약점</th><th scope="col">전체</th>
          {Object.values(states).map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{[...summary].map(([advisory, counts]) => <tr key={advisory}>
          <th scope="row">{advisory}</th><td>{Object.values(counts).reduce((sum, count) => sum + count, 0)}</td>
          {Object.keys(states).map(state => <td key={state}>{counts[state] ?? 0}</td>)}
        </tr>)}</tbody>
      </table></div>}
    </section>

    {!!actions.length && <section className="grid gap-3" aria-labelledby="actions">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="actions">조치 목록</h2>
        <label className="text-sm"><input type="checkbox" checked={openOnly}
          onChange={event => setOpenOnly(event.target.checked)} /> 미완료만 보기</label>
      </div>
      <div className="overflow-x-auto"><table className="ledger-table">
        <thead><tr>{['취약점', 'ID', '고객', '서비스', '환경', '구성요소', '등록 당시 버전', '조치 버전', '담당자', '상태', '처리']
          .map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{shown.map(action => <Fragment key={action.id}><tr>
          <td>{action.advisory}</td><td>{action.asset_key}</td><OwnerCell place={action} /><ProductCell place={action} /><td>{env(action.environment)}</td>
          <td>{action.component}</td><td className="wrap">{action.before_version}</td><td className="wrap">{action.target_version ?? '-'}{action.applied_version &&
            <span className="cell-sub">적용 {action.applied_version} · {action.worker}</span>}</td>
          <td>{action.assignee ?? '-'}{action.due_on && <><br />{action.due_on}까지</>}</td>
          <td><span className="action-state" data-state={action.state}>{states[action.state]}</span></td>
          <td>{action.closed_at ? day(action.closed_at) : <div className="flex gap-1">
            {action.state === 'verifying'
              ? <Button size="sm" onClick={() => setEditing({ kind: 'verify', action })}>정보 갱신</Button>
              : <Button size="sm" onClick={() => setEditing({ kind: 'work', action })}>작업 완료</Button>}
            <Button size="sm" variant="outline" onClick={() => setEditing({ kind: 'state', action })}>상태 변경</Button>
          </div>}</td>
        </tr>
        {action.note && <tr className="action-note"><td colSpan={10}>{action.note}</td></tr>}</Fragment>)}</tbody>
      </table></div>
    </section>}

    {data && <section className="grid gap-3" aria-labelledby="changes">
      <h2 id="changes">버전 변경 이력</h2>
      {!data.changes.length && <p>기록된 변경이 없습니다.</p>}
      {!!data.changes.length && <div className="overflow-x-auto"><table className="ledger-table">
        <thead><tr>{['변경일', 'ID', '고객', '서비스', '환경', '구성요소', '변경 전', '변경 후', '사유', '작업자', '검증 결과']
          .map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{data.changes.map(change => <tr key={change.id}>
          <td>{day(change.changed_at)}</td><td>{change.asset_key}</td><OwnerCell place={change} /><ProductCell place={change} /><td>{env(change.environment)}</td>
          <td>{change.component}</td><td className="wrap">{change.before_version}</td><td className="wrap">{change.after_version}</td>
          <td className="wrap">{change.reason}</td><td>{change.worker}</td><td className="wrap">{change.verification}</td>
        </tr>)}</tbody>
      </table></div>}
    </section>}

    {editing?.kind === 'register' && data && <RegisterActions rows={data.rows} onClose={close} onSaved={reload} />}
    {editing?.kind === 'work' && <FormDialog title="작업 완료" submitLabel="정보 갱신 단계로" onClose={close}
      onSubmit={async form => {
        await request(`actions/${editing.action.id}/work`, { method: 'POST',
          body: JSON.stringify({ version: text(form, 'version'), worker: text(form, 'worker') }) })
        reload()
      }}>
      <ActionTarget action={editing.action} />
      <Field label="적용한 버전"><input className={input} name="version" required maxLength={200}
        defaultValue={editing.action.applied_version ?? editing.action.target_version ?? ''} /></Field>
      <WorkerField />
      <p className="text-sm">아직 현재 버전은 바뀌지 않습니다. 다음 단계에서 실제 버전을 확인하면 반영됩니다.</p>
    </FormDialog>}
    {editing?.kind === 'verify' && <FormDialog title="정보 갱신" submitLabel="확인 결과 반영" onClose={close}
      onSubmit={async form => {
        await request(`actions/${editing.action.id}/verify`, { method: 'POST',
          body: JSON.stringify({ version: text(form, 'version'), verification: text(form, 'verification') }) })
        reload()
      }}>
      <ActionTarget action={editing.action} />
      <p>작업자 {editing.action.worker} · 적용했다고 기록한 버전 <strong>{editing.action.applied_version}</strong></p>
      <Field label="서버에서 확인한 실제 버전"><input className={input} name="version" required maxLength={200} /></Field>
      <VerificationField />
      <p className="text-sm">적용한 버전과 같으면 조치가 완료되고, 다르면 조치 중으로 돌아갑니다.</p>
    </FormDialog>}
    {editing?.kind === 'state' && <FormDialog title="상태 변경" submitLabel="변경" onClose={close} onSubmit={async form => {
      await request(`actions/${editing.action.id}/state`, { method: 'PATCH',
        body: JSON.stringify({ state: form.get('state'), note: text(form, 'note') }) })
      reload()
    }}>
      <Field label="상태"><select className={input} name="state" defaultValue={editing.action.state === 'verifying' ? 'in_progress' : editing.action.state}>
        {Object.entries(states).filter(([state]) => state !== 'done' && state !== 'verifying').map(([state, label]) =>
          <option key={state} value={state}>{label}</option>)}
      </select></Field>
      <Field label="사유"><input className={input} name="note" required maxLength={500} /></Field>
    </FormDialog>}
  </>
}
