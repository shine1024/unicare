import { useEffect, useState } from 'react'
import { Button } from './components/ui/button'

type Target = { repository_id: string; path: string; base_sha: string; providers: string[] }
type Proposal = { id: string; title: string; state: string; voc_id: string }
type Voc = { id: string; title: string }
type Preview = { spec: object; subject_hash: string; test_count: number }
type Job = {
  state: string; revision: number; error?: string; result?: {
    patch?: string; test_report?: { passed: number; total: number };
    publication?: { branch: string; commit_sha: string };
  };
}

const style = 'rounded-md border border-slate-300 bg-white px-2 py-1.5'
const example = 'normalize_percent(value)가 0 미만이면 0을, 100을 초과하면 100을 반환하도록 수정하세요. 함수 이름과 인자는 유지하세요.'

async function request<T>(path: string, reviewer?: string, body?: object): Promise<T> {
  const response = await fetch(`/api/v1/${path}`, {
    method: body ? 'POST' : 'GET',
    signal: AbortSignal.timeout(body ? 120_000 : 12_000),
    headers: {...(reviewer && {Authorization: `Bearer ${reviewer}`}), 'Content-Type': 'application/json'},
    body: body ? JSON.stringify(body) : undefined,
  })
  if (response.status === 401) throw new Error('개발 승인자 토큰 또는 로컬 API 실행 상태를 확인하세요. (401)')
  const data = await response.json()
  if (!response.ok) throw new Error(data.message ?? `요청 실패 (${response.status})`)
  return data
}

export function AIDevelopment({project}: {project: string}) {
  const [targets, setTargets] = useState<Target[]>([])
  const [proposals, setProposals] = useState<Proposal[]>([])
  const [voc, setVoc] = useState<Voc[]>([])
  const [entry, setEntry] = useState('')
  const [proposal, setProposal] = useState('')
  const [task, setTask] = useState('')
  const [provider, setProvider] = useState('')
  const [reviewer, setReviewer] = useState('')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [running, setRunning] = useState(false)
  const [approval, setApproval] = useState('')
  const [job, setJob] = useState<Job | null>(null)
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(true)
  const selected = targets.find(item => `${item.repository_id}:${item.path}` === entry)

  useEffect(() => {
    let active = true
    Promise.all([
      request<{items: Target[]}>(`projects/${project}/code-targets`),
      request<{items: Proposal[]}>(`projects/${project}/proposals`),
      request<{items: Voc[]}>(`projects/${project}/voc`),
    ]).then(([targets, proposals, voc]) => {
      if (active) {
        setTargets(targets.items)
        setVoc(voc.items)
        setProposals(proposals.items.filter(item => item.state === 'awaiting_review'))
      }
    }).catch(error => {
      if (active) setMessage(error.name === 'TimeoutError'
        ? '자가개발 정보 조회 시간이 초과됐습니다. 메뉴를 다시 열어 주세요.' : error.message)
    }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [project])

  async function perform(action: () => Promise<void>) {
    setRunning(true)
    setMessage('')
    try { await action() }
    catch (error) {
      if (error instanceof Error && error.name === 'TimeoutError') {
        setMessage('응답 시간이 초과됐습니다. 승인 이력에서 승인 상태를 확인해 주세요.')
      } else {
        setMessage(error instanceof Error ? error.message : '요청을 처리하지 못했습니다.')
      }
    }
    finally { setRunning(false) }
  }

  return <div className="grid gap-3 rounded-lg border border-slate-200 p-4">
    <h2>AI 코드 변경</h2>
    {message && <p role="status">{message}</p>}
    {loading && <p role="status">자가개발 대상과 개선 제안을 불러오는 중입니다.</p>}
    {!loading && !message && !targets.length && <p>이 프로젝트에는 등록된 변경 대상이 없습니다. 데모를 실행하려면 위에서 가상 프로젝트를 선택하세요.</p>}
    {!!targets.length && <form className="grid gap-3" onSubmit={event => {
      event.preventDefault()
      if (!selected) return
      setPreview(null); setApproval(''); setJob(null)
      void perform(async () => {
        const next = await request<Preview>(`proposals/${proposal}/code-preview`, reviewer, {
          repository_id: selected.repository_id, path: selected.path, provider, task,
        })
        setPreview(next)
      })
    }}>
      {!proposals.length && <p><a className="underline" href="#voc">고객 의견에서 개선 제안 만들기</a></p>}
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="grid gap-1">검토 대기 제안<select className={style} required value={proposal}
          onChange={e => {setProposal(e.target.value); setPreview(null)}}>
          <option value="">제안을 선택하세요</option>
          {proposals.map(item => <option key={item.id} value={item.id}>{voc.find(source => source.id === item.voc_id)?.title ?? item.title}</option>)}
        </select></label>
        <label className="grid gap-1">변경 대상<select className={style} required value={entry}
          onChange={e => {setEntry(e.target.value); setProvider(''); setPreview(null)}}>
          <option value="">파일을 선택하세요</option>
          {targets.map(item => <option key={`${item.repository_id}:${item.path}`} value={`${item.repository_id}:${item.path}`}>
            {item.repository_id} / {item.path}
          </option>)}
        </select></label>
        <label className="grid gap-1">AI 도구<select className={style} required value={provider}
          onChange={e => {setProvider(e.target.value); setPreview(null)}}>
          <option value="">도구를 선택하세요</option>
          {selected?.providers.map(name => <option key={name} value={name}>{name === 'codex' ? 'Codex' : 'Claude Code'}</option>)}
        </select></label>
        <label className="grid gap-1">개발 승인자 토큰<input className={style} type="password" required autoComplete="off"
          value={reviewer} onChange={e => setReviewer(e.target.value)} /></label>
      </div>
      <label className="grid gap-1">변경 지시<textarea className={style} required minLength={10} maxLength={800}
        value={task} onChange={e => {setTask(e.target.value); setPreview(null)}} rows={3} /></label>
      <div className="flex flex-wrap gap-2">
        {selected?.path.endsWith('/percent.py') && <Button type="button" variant="outline" onClick={() => {
          setTask(example); setPreview(null)
        }}>예시 지시 넣기</Button>}
        <Button type="submit" disabled={running || !proposals.length}>승인 내용 확인</Button>
      </div>
    </form>}
    {preview && !approval && <div className="grid gap-2">
      <p>파일 {selected?.path} · {provider} · Docker 테스트 {preview.test_count}건</p>
      <p className="break-all text-sm">기준 커밋 {selected?.base_sha} · 승인 해시 {preview.subject_hash}</p>
      <div><Button type="button" disabled={running} onClick={() => void perform(async () => {
        const entry = await request<{approval_id: string}>(`proposals/${proposal}/approvals`, reviewer, {
          decision: 'approve', reason: '화면에서 변경 범위와 검증 조건 확인',
          spec: preview.spec, subject_hash: preview.subject_hash,
        })
        setApproval(entry.approval_id)
        setProposals(items => items.filter(item => item.id !== proposal))
      })}>개발 승인</Button></div>
    </div>}
    {approval && (!job || ['queued', 'retry_wait'].includes(job.state)) && <div>
      <Button type="button" disabled={running} onClick={() => void perform(async () => {
        setJob(await request<Job>(`development-approvals/${approval}/run`, reviewer, {}))
      })}>{running ? 'AI 실행 및 테스트 중' : 'AI 개발 실행'}</Button>
    </div>}
    {job && <div className="grid gap-2">
      <p role="status">작업 상태 {job.state}{job.error ? ` · ${job.error}` : ''}</p>
      {job.result?.test_report && <p>Docker 테스트 {job.result.test_report.passed}/{job.result.test_report.total} 통과</p>}
      {job.result?.patch && <pre className="max-h-72 overflow-auto rounded bg-slate-100 p-3">{job.result.patch}</pre>}
      {job.state === 'awaiting_review' && <div className="flex gap-2">
        {([true, false] as const).map(accepted => <Button key={String(accepted)} type="button" disabled={running}
          variant={accepted ? 'default' : 'outline'} onClick={() => void perform(async () => {
            setJob(await request<Job>(`development-approvals/${approval}/review`, reviewer,
              {revision: job.revision, accepted}))
          })}>{accepted ? '결과 승인 후 로컬 브랜치 발행' : '반려'}</Button>)}
      </div>}
      {job.result?.publication && <p className="break-all">발행 브랜치 {job.result.publication.branch} · 커밋 {job.result.publication.commit_sha}</p>}
    </div>}
  </div>
}
