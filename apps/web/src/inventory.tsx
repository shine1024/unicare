import { useEffect, useState } from 'react'
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  useReactTable,
} from '@tanstack/react-table'

import type { Section } from './navigation'
import { AIDevelopment } from './ai-development'
import { Operations } from './operations'
import { Button } from './components/ui/button'

type Approval = { id: string; subject_hash: string; dispatch_state: string; job_id: string | null }
type Deployment = { id: string; state: string; release_id: string; environment_id: string; created_at: string }
type Release = { id: string; commit_sha: string; digest: string; created_at: string }
type Entity = { id: string; name: string }
type Evidence = { id: string; raw_version: string; source: string; observed_at: string }
type Version = { state: 'current' | 'conflicting' | 'stale' | 'missing'; evidence: Evidence[] }
type VersionEntry = { component_id: string; installations: {
  instance_key: string; differences: string[]; versions: Record<string, Version>
}[] }
type Page<T> = { items: T[]; next_cursor: string | null }
type Result<T> = { key: string; rows: T[]; error: string }
type TableRow = { component: string; instance: string; kind: string; version: Version }

const labels: Record<string, string> = {
  installed: '설치', running: '실행', declared: '선언',
  resolved: '해결', deployed: '배포', standard: '표준',
}
const states = { current: '최신', conflicting: '상충', stale: '오래된 근거', missing: '근거 없음' }

function useList<T>(token: string, path: string, refresh = 0) {
  const key = JSON.stringify([token, path, refresh])
  const [result, setResult] = useState<Result<T>>({ key: '', rows: [], error: '' })

  useEffect(() => {
    if (!token || !path) return
    const controller = new AbortController()
    async function load() {
      const rows: T[] = []
      let cursor: string | null = null
      do {
        const query = new URLSearchParams({ limit: '200' })
        if (cursor) query.set('cursor', cursor)
        const response = await fetch(`/api/v1/${path}?${query}`, {
          signal: controller.signal,
          headers: { Authorization: `Bearer ${token}` },
        })
        if (!response.ok) throw new Error(`조회 실패 (${response.status})`)
        const page: Page<T> = await response.json()
        rows.push(...page.items)
        cursor = page.next_cursor
      } while (cursor)
      if (!controller.signal.aborted) setResult({ key, rows, error: '' })
    }
    load().catch((error: Error) => {
      if (!controller.signal.aborted) setResult({ key, rows: [], error: error.message })
    })
    return () => controller.abort()
  }, [key, path, refresh, token])

  return result.key === key ? result : { rows: [], error: '' }
}

const column = createColumnHelper<TableRow>()
const columns = [
  column.accessor('component', { header: '컴포넌트' }),
  column.accessor('instance', { header: '인스턴스' }),
  column.accessor('kind', { header: '버전 유형', cell: ({ getValue }) => labels[getValue()] }),
  column.accessor('version.state', { header: '상태', cell: ({ getValue }) => states[getValue()] }),
  column.display({
    id: 'evidence', header: '버전 및 근거',
    cell: ({ row }) => <ul>{row.original.version.evidence.map(entry => (
      <li key={entry.id}>
        <strong>{entry.raw_version}</strong> · {entry.source} ·{' '}
        <time dateTime={entry.observed_at}>{new Date(entry.observed_at).toLocaleString('ko-KR')}</time>
      </li>
    ))}</ul>,
  }),
]

const selectStyle = 'w-full rounded-md border border-slate-300 bg-white px-2 py-1.5'

function ScopeSelect({ label, options, value, onChange }: {
  label: string; options: Entity[]; value: string; onChange: (id: string) => void
}) {
  return (
    <label className="grid gap-1 text-sm">
      {label}
      <select className={selectStyle} value={value} onChange={e => onChange(e.target.value)} disabled={!options.length}>
        <option value="">선택</option>
        {options.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
      </select>
    </label>
  )
}

export function Inventory({ section }: {section: Section}) {
  const [token, setToken] = useState('')
  const [draft, setDraft] = useState('')
  const [customer, setCustomer] = useState('')
  const [project, setProject] = useState('')
  const [environment, setEnvironment] = useState('')
  const [service, setService] = useState('')
  const [asset, setAsset] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [uploadStatus, setUploadStatus] = useState('')
  const [uploading, setUploading] = useState(false)
  const customers = useList<Entity>(token, 'customers')
  const projects = useList<Entity>(token, customer && `customers/${customer}/projects`)
  const environments = useList<Entity>(token, project && `projects/${project}/environments`)
  const services = useList<Entity>(token, environment && `environments/${environment}/services`)
  const assets = useList<Entity>(token, service ? `services/${service}/assets` : environment && `environments/${environment}/assets`)
  const approvals = useList<Approval>(token, section === 'approvals' && project ? `projects/${project}/development-approvals` : '')
  const releases = useList<Release>(token, section === 'releases' && project ? `projects/${project}/synthetic-releases` : '')
  const deployments = useList<Deployment>(token, section === 'releases' && project ? `projects/${project}/synthetic-deployments` : '')
  const components = useList<Entity>(token, customer && `customers/${customer}/components`, refresh)
  const versions = useList<VersionEntry>(token, asset && `assets/${asset}/versions`, refresh)
  const error = [customers, projects, environments, services, assets, components, versions, approvals, releases, deployments].find(result => result.error)?.error
  const names = new Map(components.rows.map(component => [component.id, component.name]))
  const rows = versions.rows.flatMap(entry => entry.installations.flatMap(installation =>
    Object.entries(installation.versions).map(([kind, version]) => ({
      component: names.get(entry.component_id) ?? entry.component_id,
      instance: installation.differences.includes('installed_vs_running')
        ? `${installation.instance_key} (설치·실행 불일치)` : installation.instance_key,
      kind,
      version,
    })),
  ))
  const table = useReactTable({ data: rows, columns, getCoreRowModel: getCoreRowModel() })

  return (
    <section className="grid gap-4" aria-labelledby="scope">
      <h2 id="scope">조회 범위</h2>
      <form className="flex flex-wrap items-end gap-2" onSubmit={event => {
        event.preventDefault()
        setToken(draft.trim())
        setCustomer(''); setProject(''); setEnvironment(''); setService(''); setAsset('')
      }}>
        <label className="grid gap-1 text-sm">
          로컬 개발 토큰
          <input className={selectStyle} value={draft} onChange={event => setDraft(event.target.value)}
            type="password" autoComplete="off" required />
        </label>
        <Button type="submit">연결</Button>
      </form>
      {token && <div className="grid gap-2 sm:grid-cols-5">
        <ScopeSelect label="고객사" options={customers.rows} value={customer}
          onChange={id => { setCustomer(id); setProject(''); setEnvironment(''); setService(''); setAsset('') }} />
        <ScopeSelect label="프로젝트" options={projects.rows} value={project}
          onChange={id => { setProject(id); setEnvironment(''); setService(''); setAsset('') }} />
        <ScopeSelect label="환경" options={environments.rows} value={environment}
          onChange={id => { setEnvironment(id); setService(''); setAsset('') }} />
        <ScopeSelect label="서비스" options={services.rows} value={service}
          onChange={id => { setService(id); setAsset('') }} />
        <ScopeSelect label="자산" options={assets.rows} value={asset} onChange={setAsset} />
      </div>}
      {section === 'collect' && token && <form className="flex flex-wrap items-end gap-2" onSubmit={async event => {
        event.preventDefault()
        const form = event.currentTarget
        const file = new FormData(form).get('snapshot')
        if (!(file instanceof File) || !file.size || file.size > 1_000_000) {
          setUploadStatus('1MB 이하 서명 파일을 선택하세요.')
          return
        }
        setUploading(true)
        setUploadStatus('가져오는 중')
        try {
          const response = await fetch('/api/v1/inventory/snapshots', {
            method: 'POST',
            headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
            body: file,
          })
          if (!response.ok) throw new Error(`가져오기 실패 (${response.status})`)
          setUploadStatus(response.status === 201 ? '가져오기 완료' : '이미 등록된 수집 파일')
          setRefresh(value => value + 1)
          form.reset()
        } catch (error) {
          setUploadStatus(error instanceof Error ? error.message : '가져오기 실패')
        } finally {
          setUploading(false)
        }
      }}>
        <label className="grid gap-1 text-sm">
          서명된 Collector 파일
          <input name="snapshot" type="file" accept=".json,application/json" required />
        </label>
        <Button type="submit" disabled={uploading}>가져오기</Button>
        <p role="status">{uploadStatus}</p>
      </form>}
      {!token && <p>로컬 개발 토큰으로 연결하면 고객사 데이터를 조회할 수 있습니다.</p>}
      {token && !project && !['overview', 'inventory', 'collect'].includes(section)
        && <p>먼저 고객사와 프로젝트를 선택하세요.</p>}
      {project && token && (section === 'risk' || section === 'contacts' || section === 'voc')
        && <Operations key={JSON.stringify([token, project])} token={token} project={project} section={section} />}
      {section === 'approvals' && project && <>
        <AIDevelopment key={JSON.stringify([token, project])} project={project} token={token} />
        <h2>개발 승인 이력</h2>
        {!approvals.rows.length && !error && <p>등록된 승인 기록이 없습니다.</p>}
        <ul className="grid gap-2">{approvals.rows.map(item => <li key={item.id} className="break-all">
          <strong>{item.dispatch_state}</strong> · 승인 {item.id}
          <p>명세 SHA-256 {item.subject_hash}</p>
          {item.job_id && <p>작업 {item.job_id}</p>}
        </li>)}</ul>
      </>}
      {section === 'releases' && project && <>
        <h2>로컬 릴리스 이력</h2>
        {!releases.rows.length && !error && <p>등록된 리허설 릴리스가 없습니다.</p>}
        <ul className="grid gap-2">{releases.rows.map(item => <li key={item.id} className="break-all">
          <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString('ko-KR')}</time>
          <p>커밋 {item.commit_sha}</p><p>SHA-256 {item.digest}</p>
        </li>)}</ul>
        <h2>배포 리허설 이력</h2>
        {!deployments.rows.length && !error && <p>등록된 배포 리허설이 없습니다.</p>}
        <ul className="grid gap-2">{deployments.rows.map(item => <li key={item.id} className="break-all">
          <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString('ko-KR')}</time>
          <p>상태 {item.state} · 릴리스 {item.release_id}</p><p>환경 {item.environment_id}</p>
        </li>)}</ul>
      </>}
      {error && <p role="alert">{error}</p>}
      {section === 'inventory' && asset && !error && !rows.length && <p role="status">표시할 버전 근거가 없습니다.</p>}
      {section === 'inventory' && !!rows.length && (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>{table.getHeaderGroups().map(group => (
              <tr key={group.id} className="bg-slate-100">{group.headers.map(header => (
                <th key={header.id} scope="col" className="p-2">
                  {flexRender(header.column.columnDef.header, header.getContext())}
                </th>
              ))}</tr>
            ))}</thead>
            <tbody>{table.getRowModel().rows.map(row => (
              <tr key={row.id} className="border-b border-slate-200">{row.getVisibleCells().map(cell => (
                <td key={cell.id} className="p-2">{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
              ))}</tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </section>
  )
}
