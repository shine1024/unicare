# 기술스택과 버전 정책

2026-12-12 공식 기술 문서를 확인했다. 아래 버전은 착수 기준 계열이다. 설치 시 해당 계열의 지원되는 보안 패치와 호환 조합을 확인해 고정한다.

| 선정 기술 | 근거 | 대안과 재검토 조건 | 도입 |
|---|---|---|---|
| React 19 / TypeScript / Vite, Node 24 LTS | 로그인 기반 SPA, 타입 검증과 빠른 개발 서버 | Next.js는 서버 렌더링 필요 시, Vue는 팀 표준 변경 시 | P0. [React](https://react.dev/) · [TypeScript](https://www.typescriptlang.org/docs/) · [Vite](https://vite.dev/guide/) · [Node](https://nodejs.org/en/about/previous-releases) |
| Tailwind 4 / shadcn/ui | CSS 토큰과 코드 소유형 구성요소로 폼·상태 표시 일관성 확보 | MUI는 사내 컴포넌트 표준과 맞출 때 | P1. [Tailwind](https://tailwindcss.com/docs/installation/using-vite) · [shadcn/ui](https://ui.shadcn.com/docs/installation/vite) |
| TanStack Table v8 | 서버 페이징·정렬과 UI 스타일을 독립적으로 관리 | AG Grid는 고급 그리드 기능과 비용 검토 후 | P1. [TanStack](https://tanstack.com/table/v8/docs/introduction) |
| Python 3.13 / FastAPI / Pydantic 2 | 타입 기반 검증과 OpenAPI, 향후 분석·AI 모듈 활용 | Django는 내장 관리 UI 중심으로 범위가 바뀔 때, Spring Boot는 사내 JVM 운영 표준이 우선일 때 | P0. [Python](https://docs.python.org/3.13/) · [FastAPI](https://fastapi.tiangolo.com/) |
| PostgreSQL 17 / SQLAlchemy 2.0 / Alembic 1.x / psycopg 3 | 테넌트·관계형 제약과 JSONB 근거, 재현 가능한 마이그레이션 | MariaDB는 인프라 표준과 JSON 접근 패턴 재검토 시, Django ORM은 프레임워크 전환 시 | P0. [PostgreSQL 지원](https://www.postgresql.org/support/versioning/) · [SQLAlchemy](https://docs.sqlalchemy.org/en/20/) · [Alembic](https://alembic.sqlalchemy.org/en/latest/) |
| Go Agent / Collector | Windows·Linux 배포용 단일 실행 파일과 공통 수집기 | Rust는 팀 역량과 메모리 안전 요구를 함께 검토, Python은 내부 PoC에 적합 | P1. [Go 지원 릴리스](https://go.dev/doc/devel/release) |
| 독립 Python Orchestrator | 실행 장애와 권한을 제품 API에서 분리하고 통제된 상태 전이를 구현 | Temporal은 장기 워크플로 복잡도가 커질 때 검토 | P3. [Python](https://docs.python.org/3.13/) |
| Redis / Celery | 예약·분산 실행과 소비자 확장 | PostgreSQL outbox와 프로세스 1개로 시작. 큐 지연 목표 미달, 분산·예약 필요가 확인되면 도입 | P4 이후 조건부. [Redis](https://redis.io/docs/latest/) · [Celery Redis](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html) |
| Codex 우선 / Claude Code 어댑터 | 공급자별 프로그램 실행과 결과를 공통 계약으로 변환 | 사람 주도 CLI나 가짜 어댑터로 대상 시스템 검증 | P3 가짜 어댑터, P4 실제 CLI 계약. [Codex](https://developers.openai.com/codex/noninteractive) · [Claude Code](https://code.claude.com/docs/en/headless) |
| Git / Forgejo | 보호 브랜치와 검토, 본사·고객사 저장소 경계 | 기존 GitLab 또는 GitHub Enterprise가 사내 표준이면 검토 | Git P0, Forgejo P4. [Git](https://git-scm.com/docs/git-worktree) · [Forgejo](https://forgejo.org/docs/latest/) |
| Jenkins LTS | 사내 빌드 노드, 승인·아티팩트 연계 | Forgejo Actions는 운영비와 기존 파이프라인 검토 후 | P4. [Jenkins Pipeline](https://www.jenkins.io/doc/book/pipeline/) · [Jenkins LTS](https://www.jenkins.io/download/lts/) |
| Docker Compose / 작업별 Docker와 Git Worktree | 로컬 DB 기동, 작업별 의존성과 제한된 실행 환경의 재현 | 네이티브 서비스는 운영팀 검토, VM은 강한 실행 격리가 필요할 때 | Compose P0 선택, Worktree P0, 격리 Worker P4. [Compose](https://docs.docker.com/compose/) · [Rootless Docker](https://docs.docker.com/engine/security/rootless/) · [Worktree](https://git-scm.com/docs/git-worktree) |

- P0에서 Vite와 TypeScript의 호환 안정 버전, FastAPI 0.x 지원 조합, Node/Python 패치를 기록한다. npm lockfile을 커밋하고 CI에서 `npm ci`를 쓴다. Python은 직접·전이 의존성과 해시를 잠그고 `pip --require-hashes`로 설치한다. Go는 지원 계열 패치와 `go.mod`·`go.sum`을 고정한다.
- 로컬 DB 예시는 `postgres:17` 태그를 사용한다. CI·파일럿 이미지는 승인된 digest를 명시한다. Forgejo는 설치 시점의 지원 LTS, Jenkins는 LTS와 호환되는 플러그인 조합을 고정한다. Codex·Claude Code는 CLI 정확 버전과 파서 fixture를 같이 고정한다. shadcn/ui 생성 코드는 변경 검토 후 커밋한다.
- 월 1회 지원 종료와 보안 공지를 확인한다. 중대 패치는 우선 검증한다. 메이저 변경 시 스키마·빌드·CLI 계약·롤백 리허설을 검증한다. 실시간 버전 문자열은 표의 계열 선택과 분리해 관리한다.

## P0 검증 조합

Node 24.24.0, React 19.3.1, Vite 7.3.8, TypeScript 5.9.3, Python 3.13.1, FastAPI 0.168.0, Pydantic 2.14.4, SQLAlchemy 2.0.59, Alembic 1.20.1, psycopg 3.3.10을 사용했다. 직접·전이 버전과 무결성 값은 잠금 파일을 기준으로 확인한다.
