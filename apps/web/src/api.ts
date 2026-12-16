const messages: Record<string, string> = {
  authentication_required: '로컬 개발 서버의 인증 설정을 확인하세요.',
  duplicate_inventory_key: '이미 등록된 항목입니다. 같은 취약점을 두 번 등록할 수 없습니다.',
  version_unchanged: '현재 버전과 같습니다. 바뀐 버전을 입력하세요.',
  action_closed: '이미 종료된 조치입니다. 목록을 새로고침하세요.',
  invalid_input: '입력값을 확인하세요. 시작·수정 버전은 해당 계열의 숫자 버전이어야 합니다.',
  advisory_exists: '이미 등록된 취약점입니다.',
  review_pending: '아직 검토하지 않은 취약점입니다. 대시보드에서 먼저 검토하세요.',
  draft_changed: '검토하는 동안 내용이 바뀌었습니다. 새로고침 후 다시 확인하세요.',
  draft_reviewed: '이미 처리된 요청입니다. 새로고침하세요.',
  work_not_finished: '작업 완료를 먼저 기록하세요. 이미 처리된 조치라면 새로고침하세요.',
  installed_version_conflicting: '현재 버전 기록이 서로 달라 먼저 확인이 필요합니다.',
  installed_version_missing: '현재 버전이 등록되지 않은 환경이 있습니다.',
}

export async function request<T>(path: string, init: RequestInit = {}) {
  const response = await fetch(`/api/v1/${path}`, {
    ...init, headers: { 'Content-Type': 'application/json', ...init.headers },
  })
  const result = await response.json()
  if (!response.ok) throw new Error(messages[result.code] || result.message || `HTTP ${response.status}`)
  return {data: result as T, tag: response.headers.get('ETag') ?? ''}
}

export async function requestAll<T>(path: string, signal?: AbortSignal) {
  const items: T[] = []
  let cursor: string | null = null
  do {
    const query: URLSearchParams = new URLSearchParams({limit: '200', ...(cursor && {cursor})})
    const {data}: {data: {items: T[]; next_cursor: string | null}} = await request(`${path}?${query}`, {signal})
    items.push(...data.items)
    cursor = data.next_cursor
  } while (cursor)
  return items
}
