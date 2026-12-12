# UniCARE 단계별 개발 지시서

## 1. 패키지 확인과 로컬 준비

압축을 풀면 `unicare/`가 프로젝트 루트다. 아래 명령은 이 디렉터리에서 실행한다. macOS/Linux 셸 기준이며 Windows에서는 Git Bash 또는 WSL을 사용할 수 있다. 사전 준비는 Git, Python 3.13, Node.js 24 LTS와 npm이다. Go는 P1부터 설치한다.

```sh
python3 scripts/check_package.py
git --version
python3 --version
node --version
npm --version
```

새 저장소로 시작하는 경우에만 `git init -b main`을 실행하고 설계 패키지를 첫 커밋으로 남긴다. 작업을 분리하려면 기준 커밋이 생긴 뒤 루트에서 `git worktree add -b work/p0-bootstrap ../unicare-p0 HEAD`를 실행한다. Codex에서 해당 Worktree를 작업 폴더로 연다. 아래 DB 설정과 이후 명령은 실제 작업 폴더를 기준으로 한다.

### 로컬 DB 선택

Docker Compose가 있는 경우 아래를 실행한다. 비밀번호는 로컬 합성 개발용이다. 다른 DB가 같은 포트를 점유하면 `UNICARE_DB_PORT`와 `UNICARE_DATABASE_URL`을 함께 변경한다.

```sh
test -f .env || cp .env.example .env
docker compose --env-file .env config --quiet
docker compose --env-file .env up -d --wait db
docker compose --env-file .env exec -T db psql -U unicare -d unicare -c 'SELECT 1'
```

Docker 없이 개발할 때는 기존 PostgreSQL 17의 로컬 관리자 계정으로 실행한다. 새 DB와 로컬 접속 전용 역할을 만들고 `.env`의 `UNICARE_DATABASE_URL`을 실제 로컬 포트와 비밀번호에 맞춘다. 기존 동명 역할·DB가 있다면 별도 테스트 이름을 사용한다.

```sql
CREATE ROLE unicare LOGIN PASSWORD 'unicare_local_only';
CREATE DATABASE unicare OWNER unicare;
```

Compose 경로에서 작업을 마치면 `docker compose --env-file .env down`으로 종료한다. 로컬 DB 볼륨은 보존된다. Worker 검증과 서비스 운영 방식은 [D-02~04](docs/DECISIONS.md)를 따른다.

## 2. Codex에 바로 넘길 첫 작업

> 먼저 AGENTS.md와 DEVELOPMENT_INSTRUCTIONS.md의 P0, TECH_STACK.md, API_SPEC.md의 상태 확인 계약을 읽어라. 현재 Git 상태와 루트 구조를 확인한 뒤 P0-01~03을 로컬 합성 환경에서 구현하고 검증해라. 동작하는 최소 API, 빈 DB 마이그레이션, React 빌드, 재현 가능한 설치 명령을 제출해라. 변경·검증 결과를 작업 ID별로 보고하고 P1은 P0 게이트 통과 후 별도 작업으로 시작해라.

Claude Code에 같은 작업을 전달할 때는 루트의 `CLAUDE.md`가 불러오는 `AGENTS.md`를 적용한다.

## 3. 작업 순서와 구현 기준

### P0 — 기반 구축

1. **P0-01** — `apps/api`, `apps/web`을 생성한다. API는 FastAPI 앱 진입점을 `apps/api/app/main.py`로 두고 루트에서 `python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000`으로 시작하도록 한다. Python 의존성 잠금, npm lockfile과 Node 버전 고정 파일을 커밋한다. Vite React TS 템플릿과 설치 버전을 선택하면 [스택 정책](docs/TECH_STACK.md)에 실제 조합을 기록한다.
2. **P0-02** — 루트 `.env`에서 설정을 읽고 DB URL을 한곳에서 파싱한다. 루트 `alembic.ini`에서 마이그레이션 경로를 지정한다. `GET /healthz`는 DB와 독립적으로 응답하고, `GET /readyz`는 짧은 타임아웃으로 DB에 `SELECT 1`을 실행한다. 처음 마이그레이션은 빈 DB로 적용한다. 운영 엔드포인트와 인증정보는 샘플에 넣지 않는다.
3. **P0-03** — 홈 화면에 UniCARE와 API 상태를 표시한다. Vite 개발 프록시에서 상태 경로를 로컬 API로 연결한다. 아래 검증 명령이 깨끗한 체크아웃에서 실행되도록 구현한다.

P0 구현 이후에 실행할 명령은 다음과 같다. API 기동 후 curl 검증은 별도 터미널에서 수행한다.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --require-hashes -r apps/api/requirements.lock
python -m alembic upgrade head
python -m pytest apps/api/tests
npm --prefix apps/web ci
npm --prefix apps/web run build
python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000
```

```sh
curl --fail http://127.0.0.1:8000/healthz
curl --fail http://127.0.0.1:8000/readyz
npm --prefix apps/web run dev -- --host 127.0.0.1
```

**완료** T00 통과, DB 단절 시 준비 상태 503, 빌드 성공.

### P1 — 인벤토리와 버전

1. **P1-01** — 고객·프로젝트·환경·서비스·자산·컴포넌트와 테넌트 복합 FK부터 구현한다. 테스트용 권한 fixture와 API의 공통 범위 검증을 추가한다. 두 가상 고객 seed와 CRUD 테스트를 만든다.
2. **P1-02** — append-only 버전 근거와 최신 근거 조회를 구현한다. 샘플 컴포넌트에 여섯 축을 채워 검증한다. shadcn/ui와 TanStack Table을 적용하고 인벤토리 필터, 상세 근거 표시, 누락·불일치 상태를 제공한다.
3. **P1-03** — `collectors` Go 모듈에 공통 관측 및 envelope를 작성한다. `collector collect --fixture … --out …`로 서명된 테스트 파일을 만들고 UI를 통해 업로드한다. 장치 키 fixture는 테스트 중 생성한다. Agent는 같은 계약으로 백오프 및 제한된 크기의 로컬 spool을 사용한다. Windows/Linux 바이너리 빌드와 설치 서비스 방식은 대상 확정 후 검증한다.

**완료** T01~03, `(cd collectors && go test ./...)`, 합성 DB의 오프라인 재반입과 테넌트 분리 검증.

### P2 — 리스크, 알림과 VOC

1. **P2-01** — 패키지 식별자·생태계별 버전 비교기를 구현하고 CVE(Ecosystem/범위·출처), EOS(지원 종료 UTC 날짜·출처), 호환성(버전이 지정된 사내 정책)을 분석한다. NVD/OSV 응답 fixture, 공급사 공지 fixture와 사내 호환 규칙을 사용한다. 불명확한 매핑은 수동 검토로 넘긴다. [NVD API](https://nvd.nist.gov/developers/vulnerabilities) · [OSV](https://docs.osv.dev/)
2. **P2-02** — 동적 담당자 행에 안정적인 폼 키를 두고 이메일·Slack 체크박스 상태를 행별 유지한다. API는 전체 목록 교체를 ETag로 보호한다. 중요 리스크 또는 VOC 상태 변경의 outbox와 채널별 fake sender를 구현한다.
3. **P2-03** — VOC 상태를 open → triaged → in_progress → resolved로 관리하고 변경 이력을 남긴다. 정제된 VOC 또는 운영 지표로 개선 제안 초안을 만들고 승인 대기함에 표시한다.

**완료** T04~06, UI에서 행 추가·삭제와 채널 조합, fake 전달·승인 기록 확인.

### P3 — 독립 Orchestrator

1. **P3-01** — 독립 Python 진입점, 마이그레이션, PostgreSQL 작업·시도·감사를 만들고 내부 접수, 상태 조회, 취소 API를 구현한다. 제품 API의 outbox 이벤트로 승인된 명세를 접수한다.
2. **P3-02** — fake 어댑터로 로컬 합성 저장소와 Worktree 생성부터 patch·검증 결과까지 연결한다. 잠금, lease, fencing, 취소·재시도, 중간 장애 복구를 구현한다.
3. **P3-03** — 개발 승인 hash 검증과 결과 리뷰를 붙인다. 본사/고객 Git을 서로 다른 합성 저장소와 테스트 주체로 재현한다.

**완료** T07과 T08의 Git 경계. 개인 PC에서 fake 작업의 성공, 실패, 취소를 재현한다.

### P4 — 격리 Worker, 빌드와 배포 리허설

1. **P4-01** — Worker 이미지와 권한 정책을 만들고 patch 전달 경계와 접근 차단을 검증한다. 고정한 Codex, Claude Code 버전에서 구조화 이벤트 fixture를 수집해 계약 테스트에 적용한다. 테스트는 fake를 기본으로 유지한다.
2. **P4-02** — Forgejo 보호 브랜치와 Jenkins PR 검증 파이프라인을 로컬 또는 승인된 가짜 대상으로 구성한다. 승인된 병합 커밋의 빌드 아티팩트에 digest와 출처를 기록한다.
3. **P4-03** — 배포 승인 및 가짜 배포기, 실패 조정, 이전 digest 복구와 감사 기록을 구현한다. 제품 운영 방식과 파일럿 보안 조건을 결정 기록에 갱신한다. Redis/Celery는 큐 지연과 분산 필요가 측정되면 별도 변경으로 도입한다.

**완료** T08~10. 이 작업의 대상은 로컬과 가짜 시스템이다. 운영 적용은 별도 승인 절차로 다룬다.
