export const sections = {
  overview: '대시보드',
  projects: '프로젝트',
  assets: '자산·수집',
  components: '구성요소·버전',
  vulnerabilities: '취약점',
  lifecycle: '지원 수명',
  compatibility: '호환성',
  actions: '조치 관리',
  reports: '보고서',
  voc: '고객 의견',
  studio: '자가개발',
  approvals: '승인 이력',
  releases: '릴리스·배포',
  settings: '설정',
} as const

export type Section = keyof typeof sections

const groups = [
  { label: '개요', routes: ['overview'] },
  { label: '기술환경 관리', routes: [
    'projects', 'assets', 'components', 'vulnerabilities', 'lifecycle', 'compatibility', 'actions', 'reports',
  ] },
  { label: 'AI 개발', routes: ['voc', 'studio', 'approvals', 'releases'] },
  { label: '관리', routes: ['settings'] },
] as const satisfies readonly { label: string; routes: readonly Section[] }[]

const legacyRoutes = {
  inventory: 'components',
  collect: 'assets',
  risk: 'vulnerabilities',
  contacts: 'projects',
} as const satisfies Record<string, Section>

export function activeSection(): Section {
  const selected = window.location.hash.slice(1)
  if (Object.hasOwn(sections, selected)) return selected as Section
  if (Object.hasOwn(legacyRoutes, selected)) return legacyRoutes[selected as keyof typeof legacyRoutes]
  return 'overview'
}

export function Navigation({ section }: { section: Section }) {
  return (
    <aside className="app-sidebar">
      <a className="app-brand" href="#overview">UniCARE</a>
      <nav aria-label="주 메뉴">
        {groups.map(({ label, routes }) => (
          <div className="app-nav-group" key={label}>
            <h2>{label}</h2>
            <ul>{routes.map(name => (
              <li key={name}>
                <a href={`#${name}`} aria-current={name === section ? 'page' : undefined}>
                  {sections[name]}
                </a>
              </li>
            ))}</ul>
          </div>
        ))}
      </nav>
    </aside>
  )
}
