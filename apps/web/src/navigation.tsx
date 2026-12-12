export const sections = {
  overview: '서비스 현황',
  inventory: '고객·자산',
  collect: 'Agent · Collector',
  risk: '기술 리스크',
  contacts: '담당자·알림',
  voc: 'VOC·개선 제안',
  approvals: '개발 승인',
  releases: '릴리스·배포',
} as const

export type Section = keyof typeof sections

export function activeSection(): Section {
  const selected = window.location.hash.slice(1)
  return Object.hasOwn(sections, selected) ? selected as Section : 'overview'
}

export function Navigation({ section }: { section: Section }) {
  return (
    <aside className="app-sidebar">
      <a className="app-brand" href="#overview">UniCARE</a>
      <nav aria-label="주 메뉴">
        {(Object.keys(sections) as Section[]).map(name => (
          <a key={name} href={`#${name}`} aria-current={name === section ? 'page' : undefined}>
            {sections[name]}
          </a>
        ))}
      </nav>
    </aside>
  )
}
