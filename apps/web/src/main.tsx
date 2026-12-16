import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Button } from './components/ui/button'
import { Inventory } from './inventory'
import { Actions, EnvironmentTable } from './ledger'
import { Advisories } from './advisories'
import { ReviewInbox } from './reviews'
import { activeSection, Navigation, sections } from './navigation'
import './style.css'

const unavailable = {
  reports: '고객사별 보고서와 내보내기 기능은 준비 중입니다.',
  settings: '사용자 권한, 수집 정책, 외부 연동 설정은 준비 중입니다.',
} as const

function App() {
  const [section, setSection] = useState(activeSection)
  const [status, setStatus] = useState('확인 중')
  const [check, setCheck] = useState(0)

  useEffect(() => {
    const change = () => setSection(activeSection())
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    const timeout = window.setTimeout(() => {
      controller.abort()
      setStatus('연결 시간 초과')
    }, 8000)
    fetch('/readyz', { signal: controller.signal })
      .then(async (response) => {
        const result = await response.json()
        setStatus(response.ok && result.status === 'ready' ? '준비 완료' : '연결 확인 필요')
      })
      .catch(() => {
        if (!controller.signal.aborted) setStatus('API 연결 실패')
      })
      .finally(() => window.clearTimeout(timeout))

    return () => {
      window.clearTimeout(timeout)
      controller.abort()
    }
  }, [check])

  return (
    <div className="app-layout">
      <Navigation section={section} />
      <main>
      <h1>{sections[section]}</h1>
      {section === 'overview' && <ReviewInbox />}
      {section === 'overview' && <section aria-labelledby="status">
        <h2 id="status">서비스 상태</h2>
        <p role="status">{status}</p>
        <div><Button variant="outline" onClick={() => { setStatus('확인 중'); setCheck(check + 1) }}>
          다시 확인
        </Button></div>
      </section>}
      {section in unavailable && (
        <section><p>{unavailable[section as keyof typeof unavailable]}</p></section>
      )}
      {section === 'components' && <EnvironmentTable />}
      {section === 'vulnerabilities' && <Advisories />}
      {section === 'actions' && <Actions />}
      <div hidden={section in unavailable || ['overview', 'actions', 'vulnerabilities', 'components'].includes(section)}><Inventory section={section} /></div>
      </main>
    </div>
  )
}

const root = document.getElementById('root')
if (!root) throw new Error('Missing root element')
createRoot(root).render(<App />)
