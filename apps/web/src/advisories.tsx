import { useCallback, useState } from 'react'
import { request, requestAll } from './api'
import { Button } from './components/ui/button'
import { Field, FormDialog, input, OwnerCell, ProductCell, env, product, service, states, text, useLoad, type Place } from './ledger'

type Range = { line: string; start: string | null; last?: string | null; fixed: string | null }
export type AdvisoryInput = {
  related_codes: string[]; code: string; alias: string | null; component: string; severity: string | null; summary: string
  criteria: string | null; ranges: Range[]; unaffected_lines: string[]; remediation: string
  mitigation: string | null; source: string; note: string | null; received_on: string
}
type Advisory = AdvisoryInput & { id: string; awaiting_review?: boolean }
export type Verdict = 'affected' | 'not_affected' | 'unknown'
export type Check = Omit<Place, 'asset'> & {
  asset_id: string; component_id: string; instance_key: string; versions: string[]
  verdict: Verdict; reason: string; state: string | null
}

export const verdicts: Record<Verdict, string> = { affected: '대상', not_affected: '비대상', unknown: '확인 필요' }
export const order: Verdict[] = ['affected', 'unknown', 'not_affected']
const loadAdvisories = (signal: AbortSignal) => requestAll<Advisory>('advisories', signal)
const rangeText = (range: Range) =>
  `${range.line} 계열: ${range.start ? `${range.start} 이상 ` : ''}${range.fixed ? `${range.fixed} 미만`
    : range.last ? `${range.last}까지 (이후 버전은 확인 필요)` : '모두 영향 (수정 버전 없음)'}`

export function Advisories() {
  const { data, error, reload } = useLoad(loadAdvisories)
  const [selected, setSelected] = useState('')
  const [adding, setAdding] = useState(false)
  const rows = [...(data ?? [])].sort((a, b) => b.received_on.localeCompare(a.received_on) || b.code.localeCompare(a.code))
  const current = rows.find(row => row.id === selected) ?? rows[0]
  return <>
    <section className="grid gap-3" aria-labelledby="advisories">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="advisories">취약점 목록</h2>
        <Button variant="outline" onClick={() => setAdding(true)}>직접 등록</Button>
      </div>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">취약점 목록을 불러오는 중입니다.</p>}
      {data && !rows.length && <p>등록된 취약점이 없습니다. 에이전트에게 취약점을 알려주면 조사해서 등록합니다.</p>}
      {!!rows.length && <div className="overflow-x-auto"><table className="ledger-table">
        <thead><tr>{['취약점', '별칭', '구성요소', '심각도', '접수일', '검토'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{rows.map(row => <tr key={row.id} aria-selected={row === current}>
          <td><button className="version-cell" type="button" onClick={() => setSelected(row.id)}>{row.code}</button></td>
          <td>{row.alias ?? '-'}</td><td>{row.component}</td><td>{row.severity?.split('\n')[0] ?? '-'}</td><td>{row.received_on}</td><td>{row.awaiting_review ? '검토 대기' : '완료'}</td>
        </tr>)}</tbody>
      </table></div>}
    </section>
    {current && <AdvisoryDetail key={current.id} advisory={current} />}
    {adding && <AddAdvisory onClose={() => setAdding(false)} onSaved={id => { setSelected(id); reload() }} />}
  </>
}

export function AdvisoryFacts({ advisory }: { advisory: AdvisoryInput }) {
  const facts: [string, string | null][] = [
    ['함께 해결', advisory.related_codes.join(', ')], ['심각도', advisory.severity], ['조치 방법', advisory.remediation], ['임시 완화', advisory.mitigation], ['내용', advisory.summary],
    ['자동 판정 기준', [...advisory.ranges.map(rangeText),
      ...(advisory.unaffected_lines.length ? [`영향 없는 계열: ${advisory.unaffected_lines.join(', ')}`] : [])].join('\n')
      || '영향 버전이 없어 모두 확인 필요로 표시합니다.'],
    ['권고문 기준', advisory.criteria], ['출처', advisory.source], ['비고', advisory.note],
  ]
  return <dl className="advisory-facts">{facts.filter(([, value]) => value).map(([label, value]) =>
    <div className="contents" key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
}

const rowKey = (row: Check) => `${row.asset_id}:${row.component_id}:${row.instance_key}`

export function VerdictFields({ rows }: { rows: Check[] }) {
  return <div className="target-list">{rows.map((row, index) => <label key={rowKey(row)} title={row.reason}>
    <select className="rounded border border-slate-300 bg-white px-1 py-1" name={`verdict-${index}`} defaultValue={row.verdict}>
      {order.map(verdict => <option key={verdict} value={verdict}>{verdicts[verdict]}</option>)}
    </select>
    <span>{row.asset_key} · {service(row)} · {row.environment}</span><span>{row.versions.join(' / ')}</span>
  </label>)}</div>
}

export function PlanFields() {
  return <>
    <Field label="조치 버전 (비우면 계열별 수정 버전)"><input className={input} name="target_version" maxLength={200} /></Field>
    <div className="grid grid-cols-2 gap-3">
      <Field label="담당자"><input className={input} name="assignee" maxLength={200} /></Field>
      <Field label="조치 예정일"><input className={input} name="due_on" type="date" /></Field>
    </div>
  </>
}

export function readPlan(form: FormData, rows: Check[]) {
  const chosen = (value: Verdict) => rows.filter((_, index) => form.get(`verdict-${index}`) === value)
    .map(({ asset_id, component_id, instance_key }) => ({ asset_id, component_id, instance_key }))
  return {
    targets: chosen('affected'), not_affected: chosen('not_affected'), target_version: text(form, 'target_version') || null,
    assignee: text(form, 'assignee') || null, due_on: text(form, 'due_on') || null,
  }
}

function AdvisoryDetail({ advisory }: { advisory: Advisory }) {
  const load = useCallback(async (signal: AbortSignal) =>
    (await request<{ items: Check[] }>(`advisories/${advisory.id}/check`, { signal })).data.items, [advisory.id])
  const { data, error, reload } = useLoad(load)
  const [confirming, setConfirming] = useState(false)
  const rows = [...(data ?? [])].sort((a, b) => order.indexOf(a.verdict) - order.indexOf(b.verdict)
    || a.asset_key.localeCompare(b.asset_key, 'ko', { numeric: true }))
  const pending = rows.filter(row => !row.state)
  return <>
    <section className="grid gap-3" aria-labelledby="check">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><h2 id="check">{advisory.code} 대상 여부</h2>
          <p className="text-sm">현재 {advisory.component} 버전으로 판정합니다.</p></div>
        {advisory.awaiting_review ? <a className="underline" href="#overview">대시보드에서 검토하기</a> : <Button disabled={!pending.length} onClick={() => setConfirming(true)}>
          {data && !pending.length ? '모두 판정 완료' : `판정 확정${data ? ` (${pending.length})` : ''}`}</Button>}
      </div>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">대상 여부를 확인하는 중입니다.</p>}
      {data && !rows.length && <p>{advisory.component} 버전이 등록된 환경이 없습니다.</p>}
      {!!rows.length && <>
        <p>{order.map(verdict => `${verdicts[verdict]} ${rows.filter(row => row.verdict === verdict).length}`).join(' · ')}</p>
        <div className="overflow-x-auto"><table className="ledger-table">
          <thead><tr>{['ID', '고객', '서비스', '환경', '현재 버전', '현재 판정', '이유', '조치 상태']
            .map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
          <tbody>{rows.map(row => <tr key={rowKey(row)}>
            <td>{row.asset_key}</td><OwnerCell place={row} /><ProductCell place={row} /><td>{env(row.environment)}</td><td>{row.versions.join(' / ')}</td>
            <td><span className="verdict" data-verdict={row.verdict}>{verdicts[row.verdict]}</span></td><td>{row.reason}</td>
            <td>{row.state ? <span className="action-state" data-state={row.state}>{states[row.state]}</span> : '미확정'}</td>
          </tr>)}</tbody>
        </table></div>
        <p className="text-sm"><a className="underline" href="#actions">조치 관리에서 진행하기</a></p>
      </>}
    </section>
    <section className="grid gap-3" aria-labelledby="facts">
      <h2 id="facts">조치 방법과 취약점 정보</h2>
      <AdvisoryFacts advisory={advisory} />
    </section>
    {confirming && <FormDialog title="판정 확정" submitLabel="확정" onClose={() => setConfirming(false)} onSubmit={async form => {
      const plan = readPlan(form, pending)
      if (!plan.targets.length && !plan.not_affected.length) throw new Error('대상 또는 비대상으로 확정할 환경을 선택하세요.')
      await request('actions', { method: 'POST', body: JSON.stringify({
        advisory: advisory.code, ...plan,
      }) })
      reload()
    }}>
      <p className="text-sm">대상은 조치 목록에 등록됩니다. 확인 필요로 둔 환경은 미확정으로 남습니다.</p>
      <VerdictFields rows={pending} />
      <PlanFields />
    </FormDialog>}
  </>
}

function AddAdvisory({ onClose, onSaved }: { onClose: () => void; onSaved: (id: string) => void }) {
  return <AdvisoryForm title="취약점 직접 등록" submitLabel="등록하고 대상 확인" onClose={onClose} onSubmit={async body => {
    const { data } = await request<Advisory>('advisories', { method: 'POST', body: JSON.stringify(body) })
    onSaved(data.id)
  }} />
}

export function AdvisoryForm({ title, submitLabel, value, onSubmit, onClose }: {
  title: string; submitLabel: string; value?: AdvisoryInput
  onSubmit: (body: AdvisoryInput) => Promise<unknown>; onClose: () => void
}) {
  const [ranges, setRanges] = useState(() => (value?.ranges.length ? value.ranges : [undefined]).map((range, key) => ({ key, range })))
  return <FormDialog title={title} submitLabel={submitLabel} onClose={onClose} onSubmit={form => {
    const optional = (name: string) => text(form, name) || null
    return onSubmit({
      related_codes: value?.related_codes ?? [], code: text(form, 'code'), alias: optional('alias'), component: text(form, 'component'), severity: optional('severity'),
      summary: text(form, 'summary'), criteria: optional('criteria'), remediation: text(form, 'remediation'),
      mitigation: optional('mitigation'), source: text(form, 'source'), note: value?.note ?? null,
      received_on: text(form, 'received_on'),
      ranges: ranges.map(({ key }) => ({ line: text(form, `line-${key}`), start: optional(`start-${key}`),
        last: optional(`last-${key}`), fixed: optional(`fixed-${key}`) })),
      unaffected_lines: text(form, 'unaffected').split(/[\s,]+/).filter(Boolean),
    })
  }}>
    <div className="grid grid-cols-2 gap-3">
      <Field label="취약점 번호"><input className={input} name="code" defaultValue={value?.code} required maxLength={100} placeholder="CVE-2026-0000" /></Field>
      <Field label="별칭 (선택)"><input className={input} name="alias" defaultValue={value?.alias ?? undefined} maxLength={200} /></Field>
      <Field label="구성요소"><select className={input} name="component" defaultValue={value?.component}>
        {['JDK', 'Tomcat', 'Jenkins', 'DB', 'Scouter'].map(name => <option key={name}>{name}</option>)}</select></Field>
      <Field label="접수일"><input className={input} name="received_on" type="date" required
        defaultValue={value?.received_on ?? new Date().toLocaleDateString('sv-SE')} /></Field>
    </div>
    <Field label="심각도 (선택)"><input className={input} name="severity" defaultValue={value?.severity ?? undefined} maxLength={200} placeholder="CVSS 8.1 높음" /></Field>
    <Field label="취약점 내용"><textarea className={input} name="summary" defaultValue={value?.summary} required maxLength={5000} rows={4} /></Field>
    <Field label="권고문 기준 (선택)"><textarea className={input} name="criteria" defaultValue={value?.criteria ?? undefined} maxLength={5000} rows={4} /></Field>
    <fieldset className="grid gap-2"><legend className="text-sm">영향 버전</legend>
      {ranges.map(({ key, range }) => <div className="flex items-end gap-2" key={key}>
        <Field label="계열"><input className={input} name={`line-${key}`} defaultValue={range?.line} required placeholder="21" /></Field>
        <Field label="시작 버전 (선택)"><input className={input} name={`start-${key}`} defaultValue={range?.start ?? undefined} placeholder="처음부터" /></Field>
        <Field label="수정된 버전"><input className={input} name={`fixed-${key}`} defaultValue={range?.fixed ?? undefined} placeholder="21.0.13.1" /></Field>
        <Field label="또는 마지막 영향"><input className={input} name={`last-${key}`} defaultValue={range?.last ?? undefined} placeholder="21.0.13" /></Field>
        <Button type="button" variant="outline" aria-label="영향 버전 삭제" disabled={ranges.length === 1}
          onClick={() => setRanges(items => items.filter(item => item.key !== key))}>삭제</Button>
      </div>)}
      <div><Button type="button" variant="outline" size="sm"
        onClick={() => setRanges(items => [...items, { key: Math.max(...items.map(item => item.key)) + 1, range: undefined }])}>계열 추가</Button></div>
    </fieldset>
    <Field label="영향 없는 계열 (선택, 쉼표로 구분)"><input className={input} name="unaffected" defaultValue={value?.unaffected_lines.join(', ')} placeholder="8, 11" /></Field>
    <Field label="조치 방법"><textarea className={input} name="remediation" defaultValue={value?.remediation} required maxLength={5000} rows={3} /></Field>
    <Field label="임시 완화 (선택)"><textarea className={input} name="mitigation" defaultValue={value?.mitigation ?? undefined} maxLength={5000} /></Field>
    <Field label="출처"><textarea className={input} name="source" defaultValue={value?.source} required maxLength={5000} placeholder="권고문 주소" /></Field>
  </FormDialog>
}
