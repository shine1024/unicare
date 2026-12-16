# UniCARE 설계와 업무 흐름

초기 논의와 공유된 그림의 흐름을 현재 저장소에 대조한 기록이다. 기술 설계는 [ARCHITECTURE.md](ARCHITECTURE.md), 작업 상태와 복구는 [ORCHESTRATOR.md](ORCHESTRATOR.md), 결정 및 미확정 사항은 [DECISIONS.md](DECISIONS.md)에서 관리한다. 화면 그룹과 명칭은 [개발설계서 v0.2](UniCARE_개발설계서.md)의 메뉴 목록을 기준으로 한국어 이름을 사용한다.

그림의 실선은 로컬 코드에 연결된 경로다. 태그로 검증 범위를 표시한다. 점선은 추가 구현 또는 실환경 검증이 필요한 경로다.

## 전체 기술 구조

```mermaid
flowchart TD
  UI["UniCARE 운영 화면<br/>React · TypeScript · Vite"] --> API["제품 API<br/>FastAPI"]
  API --> DB[("제품 PostgreSQL<br/>인벤토리 · VOC · 승인 · 이력")]
  API --> OUT["승인된 작업 대기열<br/>PostgreSQL"]
  OUT -->|"릴레이 명령"| OR["독립 Agent Orchestrator"]
  OR --> ODB[("Orchestrator PostgreSQL<br/>작업 · 시도 · 감사")]
  OR --> WT["작업별 Git Worktree"]
  WT --> DO["Docker에서 합성 Worker 검증"]
  OR --> CX["Codex<br/>유지보수 메모·합성 Python 변경 실호출 검증"]
  OR -. "실호출 검증 필요" .-> CL["Claude Code"]
  WT --> LOCAL["로컬 Git 검토 브랜치"]
  LOCAL -.-> GH["GitHub 초안 PR<br/>API 모의 검증"]
  GH -.-> CI["Jenkins 빌드·검증<br/>설정 작성"]
  OUT -. "처리량이 필요할 때 검토" .-> CEL["Redis · Celery"]
```

개인 PC에서는 감독 하에 Worktree와 합성 저장소를 사용할 수 있다. Docker Worker는 별도의 실행 경계를 제공한다. 실제 Codex 호출은 메모 작성과 합성 Python 파일 한 개를 대상으로 검증했다. 코드 변경은 Docker 함수 테스트를 통과해야 검토·발행할 수 있다. 분석·개발·검증 Agent를 각각 운영하고 병렬로 조율하는 구조는 초기 설계의 목표다.

## 기술환경 수집부터 위험 확인까지

```mermaid
flowchart LR
  AG["Go Agent<br/>합성 설치·실행 정보 송신"] --> IN["Collector API<br/>서명 · 권한 · 중복 확인"]
  OFF["오프라인 Collector<br/>서명 파일"] --> IN
  GIT["Git 매니페스트·lockfile"] -.-> IN
  BUILD["빌드·배포 시스템<br/>SBOM·릴리스 정보"] -.-> IN
  IN --> DB[("기술환경 Inventory")]
  DB --> VERSION["6종 버전 근거·이력"]
  DB --> ENGINE["합성 CVE·EOS·호환성 판정"]
  ENGINE --> UI["리스크 화면"]
  ENGINE --> QUEUE["담당자별 알림 대기열"]
  QUEUE --> FAKE["테스트 발송"]
  QUEUE -.-> REAL["실제 이메일·Slack"]
  ENGINE -.-> REPORT["고객사별 보고서"]
```

Agent와 Collector는 동일한 서명 스냅샷 계약을 사용한다. Collector 파일의 첫 반입, 동일 파일 재반입, 변조 거부를 로컬에서 검증했다. 실제 운영체제 수집, Git·빌드 원천 수집, 고객사 단위 영향도·변경 감지, 고객 보고서와 외부 발송은 구현 범위가 남아 있다.

## VOC부터 승인된 유지보수까지

```mermaid
flowchart LR
  VOC["VOC 등록·분류·상태 변경"] --> DRAFT["개선 제안 검토함<br/>현재 합성 제안"]
  DRAFT --> CHECK{"사람의 개발 승인"}
  CHECK -->|"승인"| JOB["승인 명세 해시 · 기본 커밋 · 경로 묶기"]
  CHECK -->|"반려"| STOP["종료·기록"]
  JOB --> OR["Orchestrator 작업 접수"]
  OR --> WORK["작업별 Worktree<br/>메모 생성 또는 검증된 합성 코드 변경"]
  WORK --> VERIFY["허용 경로·patch 검증"]
  VERIFY --> REVIEW{"사람의 결과 검토"}
  REVIEW -->|"통과"| BR["로컬 검토 브랜치 발행"]
  REVIEW -->|"반려"| STOP
  BR -.-> PR["GitHub 초안 PR과 CI"]
```

독립 실행 상태에는 대기, 준비, 실행, 검증, 검토 대기, 완료가 있다. 일시 실패는 제한적으로 재시도한다. 취소 후 종료 여부가 불확실하거나 실행권이 만료되면 사람이 조정한다. 실제 운영은 고객 데이터 반출 정책과 작업 권한 조건을 먼저 확정해야 한다.

## 릴리스·배포·롤백

```mermaid
flowchart LR
  COMMIT["검토된 커밋"] --> ART["아카이브 · Git SHA · SHA-256"]
  ART --> APPROVAL{"별도 배포 승인"}
  APPROVAL -->|"대상 환경·해시·만료 확인"| REHEARSE["가짜 대상에 적용"]
  REHEARSE -->|"성공"| HISTORY["배포 이력"]
  REHEARSE -->|"실패"| KEEP["이전 성공 릴리스 유지"]
  HISTORY -->|"별도 롤백 승인"| ROLLBACK["이전 릴리스로 복구 리허설"]
  REHEARSE -.-> LIVE["파일럿 배포와 DB 복구 훈련"]
```

## 초기 설계 대비 업무별 현황

| 업무 | 확인한 구현·검증 | 파일럿 전 남은 범위 |
|---|---|---|
| 제품 운영 | 로컬 인증, 고객 범위 분리, 고객·프로젝트·서비스·환경·자산·컴포넌트 API 및 조회 | 실제 인증과 승인 역할, 프로젝트 상세 탭 |
| 기술환경 수집 | Go 합성 Agent·Collector, 서명 반입, 중복·변조 검사 | 실제 Windows·Linux Probe와 설치, Git·빌드·배포 원천 수집, 키 운영 |
| 위험·알림 | 버전 근거 이력, 합성 CVE·EOS·호환성, 담당자별 가짜 발송 | 실제 데이터 공급원, 영향 고객사·변경 감지, 조치 추적, 이메일·Slack·보고서 |
| 요청·개발 승인 | VOC 상태와 합성 제안, 역할 분리 및 명세 해시 승인 | 실제 운영 지표·VOC로 제안 생성, 실사용 권한 |
| 자율개발 | 독립 작업 DB, Worktree, 합성 Docker Worker, Codex 메모·합성 Python 변경 실호출, Docker 테스트와 로컬 Git 발행 | 분석·개발·검증 Agent의 실제 역할별 작업과 병렬 운영, Claude Code 실호출 |
| Git·빌드·배포 | GitHub 원격 등록, 초안 PR API 모의 검증, Jenkins 설정, 아카이브 무결성, 가짜 배포·롤백 | 실제 원격 PR·CI·브랜치 보호, 승인된 파일럿과 백업 복원 |

화면의 업무 범위가 바뀌면 이 문서와 [REQUIREMENTS.md](REQUIREMENTS.md)를 함께 검토한다. 실제 연동을 검증하면 관련 업무 행에 검증 범위와 남은 조건을 갱신한다.

## 개발설계서 기준 화면 범위

| 그룹 | 메뉴 | 현재 화면 |
|---|---|---|
| 개요 | 대시보드 | API 준비 상태 |
| 기술환경 관리 | 프로젝트 | 고객·프로젝트 범위 선택과 담당자·알림 편집 |
| 기술환경 관리 | 자산·수집, 구성요소·버전 | 서명 파일 반입, 전체 환경 버전 표와 변경 기록, 자산별 여섯 가지 버전과 근거 |
| 기술환경 관리 | 취약점 | 취약점 등록, 현재 버전 기준 대상 자동 판정과 이유, 판정 확정, 조치 방법 |
| 기술환경 관리 | 지원 수명, 호환성 | 유형별 합성 평가, 판정 이유와 규칙 버전·출처 |
| 기술환경 관리 | 조치 관리 | 취약점별 현황, 조치 등록 → 작업 완료 → 정보 갱신 → 조치 완료, 버전 변경 이력 |
| 기술환경 관리 | 보고서 | 준비 중 안내 |
| AI 개발 | 고객 의견, 자가개발, 승인 이력, 릴리스·배포 | VOC와 제안, 합성 코드 변경 실행, 개발 승인 이력, 로컬 릴리스·배포 이력 |
| 관리 | 설정 | 준비 중 안내 |

기존 해시 링크 `#inventory`, `#collect`, `#risk`, `#contacts`는 각각 구성요소·버전, 자산·수집, 취약점, 프로젝트를 연다. 합성 리스크 평가는 프로젝트 전체에서 실행하고 각 조회 화면에는 해당 유형의 결과를 표시한다.

## 에이전트 중심 보안 절차

1. 유입: 사용자가 에이전트에게 취약점이나 조치 결과를 말하거나, 매일 점검(`scripts/watch_vulnerabilities.py`)이 관리 중인 제품의 새 취약점을 찾는다.
2. 조사와 판정: 에이전트가 제조사 공지를 확인하고 현재 버전과 비교한다. 관리 중인 제품의 취약점은 대상이 아니어도 바로 목록에 등록하고 검토를 요청한다. 같은 릴리스로 해결되는 취약점은 한 건으로 묶는다.
3. 검토: 사용자가 대시보드에서 근거와 판정을 보고 수정, 승인 또는 반려한다. 판정·조치·버전은 승인해야 반영되고, 반려한 취약점은 목록에서 빠지며 요청 기록은 남는다.
4. 조치: 승인된 대상이 조치 목록에 등록된다. 작업 결과를 에이전트에게 알려주면 같은 방식으로 검토 요청이 올라온다.

슬랙 아침 요약은 점검 뒤 `scripts/daily_summary.py`가 보낸다(`.env`의 `SLACK_WEBHOOK_URL`). 서비스 실행은 `scripts/run-poc.sh`, 매일 점검 켜기와 끄기는 `scripts/daily-watch.sh on 9`, `scripts/daily-watch.sh off`다.
