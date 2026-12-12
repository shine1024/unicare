import { useEffect, useState } from 'react'
import { Button } from './components/ui/button'

type Contact = {
  id?: string; name: string; email: string | null; slack_id: string | null
  notify_email: boolean; notify_slack: boolean; email_verified?: boolean; slack_verified?: boolean
}
type Voc = { id: string; title: string; summary: string; state: string }
type Risk = { id: string; kind: string; rule_id: string; severity: string; status: string; reason: string }
type Proposal = { id: string; title: string; state: string; effect: string; risk: string; acceptance: string }

const blank = (): Contact => ({name: '', email: null, slack_id: null, notify_email: false, notify_slack: false})
const nextState: Record<string, string> = {open: 'triaged', triaged: 'in_progress', in_progress: 'resolved'}
const stateLabel: Record<string, string> = {
  open: '접수', triaged: '검토', in_progress: '진행 중', resolved: '완료',
  awaiting_review: '승인 대기', affected: '조치 필요', clear: '해당 없음', unknown: '미판정',
}
const input = 'rounded-md border border-slate-300 px-2 py-1.5'

async function request<T>(token: string, path: string, init: RequestInit = {}) {
  const response = await fetch(`/api/v1/${path}`, {
    ...init, headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', ...init.headers },
  })
  const result = await response.json()
  if (!response.ok) throw new Error(result.message || `HTTP ${response.status}`)
  return {data: result as T, tag: response.headers.get('ETag') ?? ''}
}

export function Operations({token, project, section}: {token: string; project: string; section: 'risk' | 'contacts' | 'voc'}) {
  const [contacts, setContacts] = useState<{key: string; value: Contact}[]>([])
  const [etag, setEtag] = useState('')
  const [risks, setRisks] = useState<Risk[]>([])
  const [voc, setVoc] = useState<Voc[]>([])
  const [proposals, setProposals] = useState<Proposal[]>([])
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const prefix = `projects/${project}`
  const getContacts = () => request<{rows: Contact[]}>(token, `${prefix}/contacts`)
  const getLists = () => Promise.all([
    request<{items: Risk[]}>(token, `${prefix}/risks`),
    request<{items: Voc[]}>(token, `${prefix}/voc`),
    request<{items: Proposal[]}>(token, `${prefix}/proposals`),
  ])

  useEffect(() => {
    let active = true
    Promise.all([getContacts(), getLists()]).then(([saved, [risk, requests, drafts]]) => {
      if (!active) return
      setContacts(saved.data.rows.map(value => ({key: value.id!, value})))
      setEtag(saved.tag)
      setRisks(risk.data.items); setVoc(requests.data.items); setProposals(drafts.data.items)
    }).catch((error: Error) => { if (active) setStatus(error.message) })
    return () => { active = false }
  }, [token, project])

  async function perform(action: () => Promise<void>, message: string) {
    setBusy(true)
    try { await action(); setStatus(message) }
    catch (error) { setStatus(error instanceof Error ? error.message : '작업을 완료하지 못했습니다.') }
    finally { setBusy(false) }
  }

  async function refresh() {
    const [risk, requests, drafts] = await getLists()
    setRisks(risk.data.items); setVoc(requests.data.items); setProposals(drafts.data.items)
  }

  function editContact(key: string, edit: Partial<Contact>) {
    setContacts(rows => rows.map(row => row.key === key ? {...row, value: {...row.value, ...edit}} : row))
  }

  return <div className="grid gap-5 border-t border-slate-200 pt-4">
    <p role="status">{status}</p>
    {section === 'risk' && <div className="grid gap-2">
      <h3 className="font-semibold">기술 리스크</h3>
      <div><Button disabled={busy} onClick={() => perform(async () => {
        await request(token, `${prefix}/risks/evaluate`, {method: 'POST'}); await refresh()
      }, '합성 규칙으로 평가했습니다.')}>리스크 평가</Button></div>
      <ul className="grid gap-1">{risks.map(risk => <li key={risk.id}>
        {risk.kind.toUpperCase()} · {stateLabel[risk.status]} · {risk.reason}
      </li>)}</ul>
    </div>}
    {section === 'contacts' && <form className="grid gap-2" onSubmit={event => {
      event.preventDefault()
      void perform(async () => {
        const saved = await request<{rows: Contact[]}>(token, `${prefix}/contacts`, {
          method: 'PUT', headers: {'If-Match': etag},
          body: JSON.stringify({rows: contacts.map(({value: {email_verified, slack_verified, ...value}}) => value)}),
        })
        setContacts(saved.data.rows.map(value => ({key: value.id!, value}))); setEtag(saved.tag)
      }, '담당자 설정을 저장했습니다.')
    }}>
      <h3 className="font-semibold">담당자 및 알림</h3>
      {contacts.map(({key, value}) => <fieldset className="flex flex-wrap items-center gap-2" key={key}>
        <input className={input} aria-label="담당자 이름" placeholder="이름" required
          value={value.name} onChange={e => editContact(key, {name: e.target.value})} />
        <input className={input} type="email" aria-label="담당자 이메일" placeholder="이메일"
          value={value.email ?? ''} onChange={e => editContact(key, {email: e.target.value || null, notify_email: false, email_verified: false})} />
        <input className={input} aria-label="Slack 사용자 ID" placeholder="Slack 사용자 ID"
          value={value.slack_id ?? ''} onChange={e => editContact(key, {slack_id: e.target.value || null, notify_slack: false, slack_verified: false})} />
        <label><input type="checkbox" checked={value.notify_email} disabled={!value.email_verified}
          onChange={e => editContact(key, {notify_email: e.target.checked})} /> 이메일</label>
        <label><input type="checkbox" checked={value.notify_slack} disabled={!value.slack_verified}
          onChange={e => editContact(key, {notify_slack: e.target.checked})} /> Slack</label>
        <Button type="button" variant="outline" onClick={() => setContacts(rows => rows.filter(row => row.key !== key))}>삭제</Button>
      </fieldset>)}
      <div className="flex gap-2">
        <Button type="button" variant="outline" onClick={() => setContacts(rows => [...rows, {key: crypto.randomUUID(), value: blank()}])}>담당자 추가</Button>
        <Button type="submit" disabled={busy || !etag}>저장</Button>
      </div>
    </form>}
    {section === 'voc' && <>
    <form className="grid gap-2" onSubmit={event => {
      event.preventDefault()
      const form = event.currentTarget
      const data = new FormData(form)
      void perform(async () => {
        await request(token, `${prefix}/voc`, {method: 'POST',
          body: JSON.stringify({title: data.get('title'), summary: data.get('summary'), source: 'manual'})})
        form.reset(); await refresh()
      }, 'VOC를 등록했습니다.')
    }}>
      <h3 className="font-semibold">VOC</h3>
      <input className={input} name="title" placeholder="제목" aria-label="VOC 제목" required maxLength={200} />
      <textarea className={input} name="summary" placeholder="내용" aria-label="VOC 내용" required maxLength={5000} />
      <div><Button disabled={busy} type="submit">VOC 등록</Button></div>
    </form>
    <ul className="grid gap-2">
      {voc.map(item => <li className="flex flex-wrap items-center gap-2" key={item.id}>
        <span>{item.title} · {stateLabel[item.state]}</span>
        {nextState[item.state] && <Button variant="outline" disabled={busy} onClick={() => perform(async () => {
          await request(token, `voc/${item.id}/state`, {method: 'PATCH',
            body: JSON.stringify({state: nextState[item.state], reason: '운영 화면에서 상태 변경'})})
          await refresh()
        }, 'VOC 상태를 변경했습니다.')}>{stateLabel[nextState[item.state]]}</Button>}
        <Button variant="outline" disabled={busy} onClick={() => perform(async () => {
          await request(token, `voc/${item.id}/proposals`, {method: 'POST'}); await refresh()
        }, '가짜 어댑터가 개선 제안 초안을 만들었습니다.')}>개선 제안</Button>
      </li>)}
    </ul>
    <div>
      <h3 className="font-semibold">개선 제안 검토함</h3>
      <ul className="grid gap-2">{proposals.map(item => <li key={item.id}>
        <strong>{item.title}</strong> · {stateLabel[item.state]}
        <p>{item.effect}</p><p>{item.risk}</p><p>{item.acceptance}</p>
      </li>)}</ul>
    </div>
    </>}
  </div>
}
