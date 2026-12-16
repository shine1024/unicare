import { useEffect, useState } from 'react'
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  useReactTable,
} from '@tanstack/react-table'

import type { Section } from './navigation'
import { AIDevelopment } from './ai-development'
import { Operations, riskKinds } from './operations'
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

function useList<T>(path: string, refresh = 0) {
  const key = JSON.stringify([path, refresh])
  const [result, setResult] = useState<Result<T>>({ key: '', rows: [], error: '' })

  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(12_000)])
    async function load() {
      const rows: T[] = []
      let cursor: string | null = null
      do {
        const query = new URLSearchParams({ limit: '200' })
        if (cursor) query.set('cursor', cursor)
        const response = await fetch(`/api/v1/${path}?${query}`, {
          signal,
        })
        if (response.status === 401 && path === 'customers') {
          throw new Error('로컬 개발 서버의 인증 설정을 확인하세요. (401)')
        }
        if (!response.ok) throw new Error(`조회 실패 (${response.status})`)
        const page: Page<T> = await response.json()
        rows.push(...page.items)
        cursor = page.next_cursor
      } while (cursor)
      if (!controller.signal.aborted) setResult({ key, rows, error: '' })
    }
    load().catch((error: Error) => {
      if (!controller.signal.aborted) setResult({ key, rows: [], error: error.name === 'TimeoutError' ? '조회 시간이 초과됐습니다. 새로고침해 주세요.' : error.message })
    })
    return () => controller.abort()
  }, [key, path, refresh])

  if (result.key === key) return { ...result, loading: false }
  return { rows: [], error: '', loading: Boolean(path) }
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

function ScopeChoice({ label, options, value, onChange }: {
  label: string; options: Entity[]; value: string; onChange: (id: string) => void
}) {
  if (options.length <= 1) return null
  return (
    <fieldset className="scope-choice">
      <legend>{label}</legend>
      <div>
        {options.map(item => (
          <Button key={item.id} type="button" variant={value === item.id ? 'default' : 'outline'}
            aria-pressed={value === item.id} onClick={() => onChange(item.id)}>
            {item.name}
          </Button>
        ))}
      </div>
    </fieldset>
  )
}

function selectedScope(options: Entity[], selection: string) {
  return options.find(item => item.id === selection) ?? (options.length === 1 ? options[0] : undefined)
}

export function Inventory({ section }: {section: Section}) {
  const [selectedCustomer, setCustomer] = useState('')
  const [selectedProject, setProject] = useState('')
  const [selectedEnvironment, setEnvironment] = useState('')
  const [service, setService] = useState('')
  const [selectedAsset, setAsset] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [uploadStatus, setUploadStatus] = useState('')
  const [uploading, setUploading] = useState(false)
  const riskKind = section in riskKinds ? riskKinds[section as keyof typeof riskKinds] : undefined
  const customers = useList<Entity>('customers')
  const activeCustomer = selectedScope(customers.rows, selectedCustomer)
  const customer = activeCustomer?.id ?? ''
  const projects = useList<Entity>(customer && `customers/${customer}/projects`)
  const activeProject = selectedScope(projects.rows, selectedProject)
  const project = activeProject?.id ?? ''
  const showAssets = section === 'assets' || section === 'components'
  const environments = useList<Entity>(showAssets && project ? `projects/${project}/environments` : '')
  const activeEnvironment = selectedScope(environments.rows, selectedEnvironment)
  const environment = activeEnvironment?.id ?? ''
  const services = useList<Entity>(environment && `environments/${environment}/services`)
  const assets = useList<Entity>(environment ? (service ? `services/${service}/assets` : `environments/${environment}/assets`) : '')
  const approvals = useList<Approval>(section === 'approvals' && project ? `projects/${project}/development-approvals` : '')
  const releases = useList<Release>(section === 'releases' && project ? `projects/${project}/synthetic-releases` : '')
  const deployments = useList<Deployment>(section === 'releases' && project ? `projects/${project}/synthetic-deployments` : '')
  const activeAsset = selectedScope(assets.rows, selectedAsset)
  const asset = activeAsset?.id ?? ''
  const components = useList<Entity>(section === 'components' && customer ? `customers/${customer}/components` : '', refresh)
  const versions = useList<VersionEntry>(asset && `assets/${asset}/versions`, refresh)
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
      <h2 id="scope">{section === 'components' ? '버전 근거 상세' : '작업 범위'}</h2>
      {customers.loading && <p role="status">고객사 목록을 불러오는 중입니다.</p>}
      {!customers.loading && !customers.error && !customers.rows.length && <p>등록된 고객사가 없습니다.</p>}
      {customers.rows.length > 0 && <>
        <ScopeChoice label="고객사 선택" options={customers.rows} value={customer}
          onChange={id => { setCustomer(id); setProject(''); setEnvironment(''); setService(''); setAsset('') }} />
        <ScopeChoice label="프로젝트 선택" options={projects.rows} value={project}
          onChange={id => { setProject(id); setEnvironment(''); setService(''); setAsset('') }} />
        {activeCustomer && <p className="scope-summary">
          {activeCustomer.name}{activeProject && <> / <strong>{activeProject.name}</strong></>}
        </p>}
        {projects.loading && <p role="status">프로젝트를 불러오는 중입니다.</p>}
        {customer && !projects.loading && !projects.error && !projects.rows.length && <p>이 고객사에 등록된 프로젝트가 없습니다.</p>}
        {showAssets && project && <>
          {(environments.loading || assets.loading) && <p role="status">환경과 자산을 불러오는 중입니다.</p>}
          {!environments.loading && !environments.error && !environments.rows.length && (
            <p>선택한 프로젝트에 등록된 환경이 없습니다. 위에서 다른 프로젝트를 선택할 수 있습니다.</p>
          )}
          {environment && !assets.loading && !assets.error && !assets.rows.length && (
            <p>선택한 범위에 등록된 자산이 없습니다.</p>
          )}
          <ScopeChoice label="환경 선택" options={environments.rows} value={environment}
            onChange={id => { setEnvironment(id); setService(''); setAsset('') }} />
          {services.rows.length > 1 && <details>
            <summary>서비스로 자산 좁히기</summary>
            <label className="grid gap-1 text-sm">
              서비스
              <select className={selectStyle} value={service}
                onChange={e => { setService(e.target.value); setAsset('') }}>
                <option value="">전체 서비스</option>
                {services.rows.map(item => <option value={item.id} key={item.id}>{item.name}</option>)}
              </select>
            </label>
          </details>}
          <ScopeChoice label="자산 선택" options={assets.rows} value={asset} onChange={setAsset} />
          {activeEnvironment && <p className="scope-summary">
            {activeEnvironment.name}{activeAsset && <> / <strong>{activeAsset.name}</strong></>}
          </p>}
        </>}
      </>}
      {section === 'assets' && <form className="flex flex-wrap items-end gap-2" onSubmit={async event => {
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
            headers: { 'Content-Type': 'application/json' },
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
      {!project && !['overview', 'projects', 'assets', 'components'].includes(section)
        && <p>먼저 고객사와 프로젝트를 선택하세요.</p>}
      {project && (riskKind || section === 'projects' || section === 'voc')
        && <Operations key={JSON.stringify([project, section])} project={project}
          section={riskKind ? 'risk' : section === 'projects' ? 'contacts' : 'voc'} riskKind={riskKind} />}
      {(section === 'studio' || section === 'approvals') && project && (
        <AIDevelopment key={project} project={project} />
      )}
      {section === 'approvals' && project && <>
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
      {section === 'components' && versions.loading && <p role="status">버전 근거를 불러오는 중입니다.</p>}
      {section === 'components' && asset && !versions.loading && !error && !rows.length && <p role="status">표시할 버전 근거가 없습니다.</p>}
      {section === 'components' && !!rows.length && (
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
