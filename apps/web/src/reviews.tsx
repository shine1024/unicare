import { useState } from 'react'
import { AdvisoryFacts, AdvisoryForm, PlanFields, VerdictFields, order, readPlan, verdicts, type AdvisoryInput, type Check } from './advisories'
import { request, requestAll } from './api'
import { Button } from './components/ui/button'
import { Field, FormDialog, input, OwnerCell, ProductCell, env, product, service, text, useLoad, type Action } from './ledger'

type ResultPayload = { version: string; worker: string; verification: string | null; reason?: string }
type Draft = {
  id: string; title: string; report: string; questions: string[]; subject_hash: string; created_at: string
  state: 'pending' | 'approved' | 'rejected'; review_note: string | null; reviewed_at: string | null
} & (
  | { kind: 'advisory'; payload: AdvisoryInput; check?: Check[] }
  | { kind: 'action_result'; payload: ResultPayload; action?: Action }
  | { kind: 'version_change'; payload: ResultPayload; target?: Check | null }
)

type Watch = { created_at: string; components: string[]; unchecked: string[]; candidates: string[]; submitted: string[]; errors: string[]; summary: string | null }

const DAY = 24 * 3600 * 1000

const kinds = { advisory: '새 취약점', action_result: '조치 결과', version_change: '버전 변경' }
const outcomes = { pending: '검토 대기', approved: '승인', rejected: '반려' }
const when = (value: string) => new Date(value).toLocaleString('ko-KR', { dateStyle: 'medium', timeStyle: 'short' })
const affected = (draft: Draft) =>
  draft.kind === 'advisory' ? (draft.check ?? []).filter(row => row.verdict === 'affected').length : 0
const load = async (signal: AbortSignal) => {
  const [pending, reviewed, actions, watch] = await Promise.all([
    requestAll<Draft>('agent-drafts', signal),
    request<{ items: Draft[] }>('agent-drafts?state=reviewed&limit=10', { signal }),
    requestAll<Action>('actions', signal),
    request<{ items: Watch[] }>('watch-runs?limit=1', { signal }),
  ])
  pending.sort((a, b) => affected(b) - affected(a))
  return { pending, reviewed: reviewed.data.items, actions, watch: watch.data.items[0] }
}

export function ReviewInbox() {
  const { data, error, reload } = useLoad(load)
  const open = (data?.actions ?? []).filter(action => !action.closed_at)
  const today = new Date().toLocaleDateString('sv-SE')
  const overdue = open.filter(action => action.due_on && action.due_on < today).length
  const verifying = open.filter(action => action.state === 'verifying').length
  const watchLate = data && (!data.watch || Date.now() - new Date(data.watch.created_at).getTime() > 1.5 * DAY)
  const todo: [string, number | boolean, string][] = data ? [
    ['검토할 에이전트 요청', data.pending.length, '#reviews'],
    ['예정일이 지난 조치', overdue, '#actions'],
    ['작업 후 실제 버전 확인(정보 갱신)이 남은 조치', verifying, '#actions'],
    ['자동 점검이 실패했거나 하루 넘게 돌지 않음', !!(watchLate || data.watch?.errors.length), '#agent'],
  ] : []
  return <>
    {data && <section className="grid gap-2" aria-labelledby="todo">
      <h2 id="todo">오늘 할 일</h2>
      {todo.some(([, count]) => count) ? <ul className="todo-list">{todo.filter(([, count]) => count).map(([label, count, target]) =>
        <li key={label}><a href={target} onClick={event => {
          const element = document.getElementById(target.slice(1))
          if (element) { event.preventDefault(); element.scrollIntoView({ behavior: 'smooth' }) }
        }}>{label}{typeof count === 'number' && <strong> {count}건</strong>}</a></li>)}</ul>
        : <p>처리할 일이 없습니다.</p>}
    </section>}
    <section className="grid gap-5" aria-labelledby="reviews">
      <div><h2 id="reviews">에이전트 검토 요청{data && ` (${data.pending.length})`}</h2>
        <p className="text-sm">취약점은 목록에 바로 등록됩니다. 판정, 조치, 버전은 승인해야 반영됩니다.</p></div>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">검토 요청을 불러오는 중입니다.</p>}
      {data && !data.pending.length && <p>검토할 요청이 없습니다. 에이전트에게 취약점 공지나 조치 결과를 알려주면 여기에 올라옵니다.</p>}
      {data?.pending.map(draft => <DraftCard key={`${draft.id}:${draft.subject_hash}`} draft={draft} onDone={reload} />)}
    </section>
    {data && <AgentStatus watch={data.watch} />}
    {!!data?.reviewed.length && <section className="grid gap-3" aria-labelledby="reviewed">
      <h2 id="reviewed">최근 검토 내역</h2>
      <div className="overflow-x-auto"><table className="ledger-table">
        <thead><tr>{['검토일', '종류', '제목', '결과', '의견'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{data.reviewed.map(draft => <tr key={draft.id}>
          <td>{draft.reviewed_at && when(draft.reviewed_at)}</td><td>{kinds[draft.kind]}</td><td>{draft.title}</td>
          <td>{outcomes[draft.state]}</td><td>{draft.review_note ?? '-'}</td>
        </tr>)}</tbody>
      </table></div>
    </section>}
  </>
}

function AgentStatus({ watch }: { watch?: Watch }) {
  const stale = watch && Date.now() - new Date(watch.created_at).getTime() > 1.5 * DAY
  return <section className="grid gap-2" aria-labelledby="agent" id="agent">
    <h2>보안 에이전트</h2>
    <details className="agent-guide"><summary>에이전트가 하는 일</summary><div className="grid gap-3 pt-3 text-sm">
      <div><strong>매일 오전 9시 자동 점검</strong><ol>
        <li>관리 중인 제품(JDK, Tomcat, Jenkins, MariaDB)에 새로 공개된 취약점을 NVD와 CVE 기록에서 찾습니다.</li>
        <li>제조사 공지로 영향 버전과 수정 버전을 확인하고, 등록된 현재 버전과 비교해 대상·비대상·확인 필요를 판정합니다.</li>
        <li>같은 패치로 해결되는 취약점은 한 건으로 묶어 취약점 목록에 등록하고 이 화면에 검토 요청을 올립니다.</li>
        <li>점검 결과를 기록하고 슬랙으로 아침 요약을 보냅니다.</li>
      </ol></div>
      <div><strong>대화로 시킬 수 있는 일</strong> (Claude Code에서)<ul>
        <li>"CVE-2026-0000 우리도 해당돼?" — 조사 후 등록</li>
        <li>"ENV-06 Tomcat 9.0.124로 올렸어, 작업자 홍길동" — 조치 결과 검토 요청</li>
        <li>서버의 <code>java -version</code> 결과 붙여넣기 — 버전 갱신 검토 요청</li>
      </ul></div>
      <div><strong>하지 않는 일</strong><ul>
        <li>승인·반려, 조치 상태와 현재 버전 변경 — 사람이 이 화면에서 승인해야 반영됩니다.</li>
        <li>외부 검색에 고객사명, 환경 ID, 우리 버전 목록 보내기 — 공개 제품명과 CVE 번호만 씁니다.</li>
        <li>확인하지 못한 수정 버전 추측 — "확인 필요"로 남기고 확인할 점에 적습니다.</li>
      </ul></div>
      <p>점검하지 못하는 것: OS(배포판·빌드 정보 없음), Scouter.</p>
    </div></details>
    {!watch ? <p>아직 점검한 기록이 없습니다.</p> : <>
      <p>마지막 점검 {when(watch.created_at)} · 관련 취약점 {watch.candidates.length}건 · 등록 {watch.submitted.length}건</p>
      {stale && <p role="alert">하루 넘게 점검하지 못했습니다.</p>}
      {!!watch.errors.length && <div role="alert">점검이 끝까지 되지 않았습니다. 다음 점검에서 다시 확인합니다.
        <ul className="list-disc pl-5">{watch.errors.slice(0, 5).map(error => <li key={error}>{error}</li>)}</ul></div>}
      <p className="text-sm">점검 대상: {watch.components.join(', ')}{!!watch.unchecked.length && ` · 점검하지 않음: ${watch.unchecked.join(', ')}`}</p>
      {watch.summary && <details className="watch-report"><summary>점검 보고</summary><p className="draft-report pt-3">{watch.summary}</p></details>}
    </>}
  </section>
}

function DraftCard({ draft, onDone }: { draft: Draft; onDone: () => void }) {
  const [dialog, setDialog] = useState<'approve' | 'edit' | 'reject' | null>(null)
  const close = () => setDialog(null)
  const path = `agent-drafts/${draft.id}`
  const send = async (method: string, suffix: string, body: object) => {
    await request(`${path}${suffix}`, { method, body: JSON.stringify({ subject_hash: draft.subject_hash, ...body }) })
    onDone()
  }
  const check = draft.kind === 'advisory' ? [...(draft.check ?? [])].sort((a, b) =>
    order.indexOf(a.verdict) - order.indexOf(b.verdict) || a.asset_key.localeCompare(b.asset_key, 'ko', { numeric: true })) : []
  const place = draft.kind === 'action_result' ? draft.action : draft.kind === 'version_change' ? draft.target : null
  return <article className="draft" aria-label={draft.title}>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h3>{draft.title}</h3><p className="text-sm">{kinds[draft.kind]} · {when(draft.created_at)}</p></div>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => setDialog('approve')}>검토 후 승인</Button>
        <Button variant="outline" onClick={() => setDialog('edit')}>내용 수정</Button>
        <Button variant="outline" onClick={() => setDialog('reject')}>반려</Button>
      </div>
    </div>
    <p className="draft-report">{draft.report}</p>
    {!!draft.questions.length && <div className="draft-questions"><strong>확인해 주세요</strong>
      <ul>{draft.questions.map(question => <li key={question}>{question}</li>)}</ul></div>}
    {draft.kind === 'advisory' ? <>
      {!check.length ? <p>{draft.payload.component} 버전이 등록된 환경이 없습니다.</p>
        : check.some(row => row.verdict !== 'not_affected') && <div className="overflow-x-auto"><table className="ledger-table">
        <thead><tr>{['판정', 'ID', '고객', '서비스', '환경', '현재 버전', '이유'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{check.filter(row => row.verdict !== 'not_affected').map(row => <tr key={`${row.asset_id}:${row.component_id}:${row.instance_key}`}>
          <td><span className="verdict" data-verdict={row.verdict}>{verdicts[row.verdict]}</span></td>
          <td>{row.asset_key}</td><OwnerCell place={row} /><ProductCell place={row} /><td>{env(row.environment)}</td><td>{row.versions.join(' / ')}</td><td>{row.reason}</td>
        </tr>)}</tbody>
      </table></div>}
      <p className="text-sm">{order.map(verdict => `${verdicts[verdict]} ${check.filter(row => row.verdict === verdict).length}`).join(' · ')}</p>
      <details><summary>{draft.payload.code} 조치 방법과 근거</summary><div className="pt-3"><AdvisoryFacts advisory={draft.payload} /></div></details>
    </> : <p>{place && <>{place.asset_key} · {service(place)} · {place.environment}<br /></>}
      {draft.kind === 'action_result' && draft.action && `${draft.action.component} ${draft.action.before_version} → `}
      {draft.kind === 'version_change' && draft.target && `${draft.target.versions.join(' / ')} → `}
      <strong>{draft.payload.version}</strong><br />작업자 {draft.payload.worker} · {draft.payload.verification
        ? `확인: ${draft.payload.verification}` : '실제 버전 확인 전 (승인하면 정보 갱신 대기로 바뀝니다)'}</p>}

    {dialog === 'approve' && <FormDialog title="승인" submitLabel="승인" onClose={close} onSubmit={form =>
      send('POST', '/approve', draft.kind === 'advisory' ? readPlan(form, check) : {})}>
      {draft.kind === 'advisory' ? <>
        <p className="text-sm">판정을 바꿀 수 있습니다. 대상은 조치 목록에 등록되고, 확인 필요는 미확정으로 남습니다.</p>
        <VerdictFields rows={check} /><PlanFields />
      </> : <p>{draft.title} 내용을 반영합니다.</p>}
    </FormDialog>}
    {dialog === 'reject' && <FormDialog title="반려" submitLabel="반려" onClose={close}
      onSubmit={async form => { await request(`${path}/reject`, { method: 'POST', body: JSON.stringify({ note: text(form, 'note') }) }); onDone() }}>
      <Field label="이유 (취약점은 목록에서 빠지고, 에이전트가 다시 작성할 때 참고합니다)"><textarea className={input} name="note" required maxLength={1000} rows={3} /></Field>
    </FormDialog>}
    {dialog === 'edit' && draft.kind === 'advisory' && <AdvisoryForm title="내용 수정" submitLabel="저장하고 다시 판정" value={draft.payload}
      onClose={close} onSubmit={payload => send('PUT', '', { payload })} />}
    {dialog === 'edit' && draft.kind !== 'advisory' && <FormDialog title="내용 수정" submitLabel="저장" onClose={close} onSubmit={form =>
      send('PUT', '', { payload: { ...draft.payload, version: text(form, 'version'), worker: text(form, 'worker'),
        verification: text(form, 'verification') || null } })}>
      <Field label="버전"><input className={input} name="version" required maxLength={200} defaultValue={draft.payload.version} /></Field>
      <Field label="작업자"><input className={input} name="worker" required maxLength={200} defaultValue={draft.payload.worker} /></Field>
      <Field label="확인 방법과 결과"><input className={input} name="verification" maxLength={500}
        required={draft.kind === 'version_change'} defaultValue={draft.payload.verification ?? ''} /></Field>
    </FormDialog>}
  </article>
}
