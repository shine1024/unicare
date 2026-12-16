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

## P1 로컬 검증 절차

P0 준비를 완료한 뒤 활성화한 Python 환경에서 최신 마이그레이션을 적용한다. 로컬 전용 테스트 인증이 필요하다. 테스트 인증 토큰은 실행 셸에서만 생성하며 파일에 저장하지 않는다.

```sh
python -m alembic upgrade head
export UNICARE_LOCAL_AUTH=1
export UNICARE_LOCAL_TOKEN_ADMIN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
python -m apps.api.app.seed_ledger
python -m uvicorn apps.api.app.main:app --host 127.0.0.1 --port 8000
```

같은 `UNICARE_LOCAL_TOKEN_ADMIN`을 설정한 다른 터미널에서 `npm --prefix apps/web ci`, `npm --prefix apps/web run dev -- --host 127.0.0.1`을 실행한다. 화면에는 토큰을 입력하지 않는다. POC 동안 로컬 개발 서버가 API 요청에 토큰을 붙이며, 토큰은 브라우저로 전달되지 않는다. 후보가 한 곳이면 자동 선택되고, 여러 곳이면 해당 고객·프로젝트·환경·자산 버튼에서 가상 고객 A와 가상 프로젝트, 테스트 환경과 예시 서비스 서버를 선택한다. **구성요소·버전**에서 합성 데이터의 여섯 가지 버전 근거와 설치·실행 불일치를 확인할 수 있다. **조치 관리**에서 **작업 완료**를 기록하고 **정보 갱신**에서 실제 버전을 확인하면 현재 버전, 변경 이력과 완료 건수가 함께 바뀐다.

Go 1.26 환경에서 수동 수집 파일을 만든다. 개인 키와 스냅샷은 저장소 밖의 임시 디렉터리에 보관한다. 로컬 공개키 등록은 로컬 인증과 loopback DB를 요구한다.

```sh
export UNICARE_LOCAL_AUTH=1
demo_dir="$(mktemp -d)"
(cd collectors && go run ./cmd/collector keygen --key "$demo_dir/key" --public "$demo_dir/public")
key_id="local-$(basename "$demo_dir")"
python -m apps.api.app.register_local_key collector "$key_id" d5a087ed-a3bd-4ad7-87fa-f907489352ae "$demo_dir/public"
(cd collectors && go run ./cmd/collector collect --fixture ../examples/snapshot-payload.json --key "$demo_dir/key" --key-id "$key_id" --out "$demo_dir/snapshot.json")
```

**자산·수집 → 서명된 Collector 파일**에 위 JSON을 가져온다. 동일 파일은 다시 적재되지 않는다. 상주 Agent를 시험할 때는 별도 키 쌍을 `agent` 모드로 등록하고 `go run ./cmd/agent --fixture ../examples/snapshot-payload.json --key … --key-id … --spool …`를 collectors에서 실행한다. Agent와 Collector는 현재 합성 Probe를 사용한다. 실제 OS 탐지 Probe·서비스 등록·키 배포는 고객 환경 검증 시 확정한다.

### 관리대장 엑셀 가져오기

[D-10](docs/DECISIONS.md)에 따라 별도 로컬 DB를 사용한다. API 프로세스에도 같은 `UNICARE_DATABASE_URL`을 설정한다. 다시 실행하면 새 행만 추가하고 화면에서 바꾼 내용은 덮어쓰지 않는다. 엑셀 내용이 서로 맞지 않는 조치는 `확인 필요`로 출력하고 완료 처리하지 않는다.

```sh
docker compose --env-file .env exec -T db psql -U unicare -d unicare -c 'CREATE DATABASE unicare_poc'
export UNICARE_LOCAL_AUTH=1 UNICARE_DATABASE_URL=postgresql+psycopg://unicare:unicare_local_only@127.0.0.1:55432/unicare_poc
python -m alembic upgrade head
python -m apps.api.app.import_workbook <관리대장.xlsx>
```

## P2 로컬 확인

P1 검증 절차로 가상 프로젝트를 연 뒤 **지원 수명**, **호환성** 중 한 곳에서 **프로젝트 리스크 평가**를 실행한다. 각 메뉴에는 해당 유형의 결과가 표시되며, 규칙과 데이터 공급원은 합성이다. **프로젝트**에서 담당자를 추가하고 저장한 뒤 로컬 관리자만 `POST /api/v1/contacts/{id}/verify-local`로 합성 수신처를 확인한다. 연락처를 다시 조회하고 이메일과 Slack을 선택한다. VOC를 등록하고 상태를 변경한 뒤 `POST /api/v1/projects/{id}/notifications/fake-drain`으로 가짜 전달 건수를 확인한다. 개선 제안은 합성 어댑터로 생성되며 검토함에 표시한다.

## P3 로컬 확인

제품 DB와 이름이 다른 로컬 DB를 만들고 `UNICARE_ORCHESTRATOR_DB`에 지정한다. `python -m orchestrator.migrate` 후 `python -m uvicorn orchestrator.main:app --host 127.0.0.1 --port 8001`을 실행한다. 별도 테스트용 `UNICARE_LOCAL_TOKEN_REVIEWER_A`, `UNICARE_ORCHESTRATOR_TOKEN`, `UNICARE_WORKFLOW_SIGNING_KEY`를 실행 셸에서 설정하고 Orchestrator URL은 `http://127.0.0.1:8001`로 둔다.

가상 저장소와 Git Worktree 루트를 준비한다. `UNICARE_ORCHESTRATOR_REPOSITORIES`는 저장소 ID를 `{"path":"/absolute/fixture","synthetic":true,"allowed_paths":["apps/api/"]}`에 매핑하는 JSON 파일이다. `UNICARE_ORCHESTRATOR_WORKDIR`에는 해당 실행용으로 만든 별도 디렉터리를 지정한다. 승인자의 요청은 `WorkSpec`의 SHA-256과 검증할 기본 커밋을 포함한다. `python -m apps.api.app.dispatch_development`와 `python -m orchestrator.worker`를 차례로 실행한다. 워커는 한 번에 한 작업을 처리한다. 내부 작업 조회에서 변경 패치, 승인·실행·검토 이력을 확인한다.

## P4 로컬 리허설

합성 Worker를 빌드할 때 검토한 Python 3.13 기반 이미지의 digest를 전달한다. 저장소 루트 기준으로 Docker에 Worker 이미지를 빌드한 뒤 로컬 이미지 ID를 고정한다.

```sh
docker build --build-arg WORKER_BASE="$UNICARE_WORKER_BASE" -t unicare-worker:local infra/worker
export UNICARE_WORKER_IMAGE="$(docker image inspect --format '{{.Id}}' unicare-worker:local)"
python -m orchestrator.worker
```

Orchestrator 검토와 취소에는 릴레이 토큰과 별도의 `UNICARE_ORCHESTRATOR_REVIEW_TOKEN`을 사용한다. Worker는 Git 메타데이터, 호스트 디렉터리, Docker 소켓, 네트워크를 받지 않는다. 호스트에서 산출물의 내용과 허용 경로를 검사한 뒤 해당 Worktree에서 검토 패치를 만든다. Codex와 Claude Code 출력은 각각 공식 문서에 따른 합성 이벤트로 계약을 검증한다. 로컬 CLI는 Codex 0.166.0 및 Claude Code 2.1.346의 버전과 출력 옵션을 확인했다. [Codex 실행 방식](https://developers.openai.com/codex/noninteractive) · [Claude Code 실행 방식](https://code.claude.com/docs/en/headless)

합성 아티팩트는 프로젝트의 `POST /api/v1/projects/{id}/synthetic-releases`로 등록한다. 환경 ID와 작업 유형을 포함해 승인 대상 해시를 조회하고, 별도 릴리스 검토자 `UNICARE_LOCAL_TOKEN_RELEASE_REVIEWER_A`로 승인한다. `POST /api/v1/environments/{id}/synthetic-deployments`에 승인 ID와 digest를 보내 가짜 적용을 리허설한다. 실패와 이전 성공 digest를 검증한 뒤 새 롤백 승인으로 적용한다. [Forgejo·Jenkins 설정](infra/ci/README.md)

## 7단계 AI 유지보수 검증

합성 저장소 정책에 `enabled_providers` 배열과 별도의 로컬 bare Git `publication_path`를 추가한다. 승인 명세에 `validation_profile: maintenance_note`와 `provider: codex` 또는 `provider: claude`를 포함한다. 두 필드는 승인 해시에 묶인다. 이 프로필은 승인된 경로에 유지보수 메모 한 개를 제안한다. CLI에는 저장소 파일과 제품 인증정보를 넘기지 않는다. 모델의 도구 실행은 꺼 두고, Docker Worker와 Git 검사로 산출물을 확인한다.

검토자는 Orchestrator에서 결과를 승인한 후 `POST /internal/v1/jobs/{id}/publish-local?expected_revision=...`를 호출한다. 승인한 패치를 로컬 검토 브랜치에 발행하고 commit 및 릴리스 아카이브 SHA-256을 남긴다.

GitHub 연동을 검증하려면 정책의 `github_repository`, `UNICARE_ENABLE_GITHUB_PUBLICATION=1`, 범위가 제한된 `UNICARE_GITHUB_REVIEW_TOKEN`을 설정한다. 로컬 검토 브랜치를 별도 승인 절차로 발행한 뒤 `POST /internal/v1/jobs/{id}/open-draft-pr?expected_revision=...`를 호출한다. GitHub에서 확인한 SHA가 검토 커밋과 일치할 때만 초안 PR을 열며 같은 브랜치의 기존 PR은 재사용한다.

## 7단계 AI 코드 변경 데모

로컬 Web의 **고객 의견**에서 개선 제안을 만든 뒤 **승인 이력** 또는 **자가개발**의 **AI 코드 변경**을 사용한다. 승인자는 변경할 파일, 기준 커밋, 도구, 검증 조건, 작업 지시를 확인한다. **개발 승인 → AI 개발 실행 → 변경 diff·테스트 검토 → 결과 승인 후 로컬 브랜치 발행**을 차례로 수행한다.

```sh
python3 scripts/setup-code-demo.py /tmp/unicare-code-demo
docker build --build-arg WORKER_BASE="$UNICARE_WORKER_BASE" -t unicare-code-worker:local infra/worker
export UNICARE_WORKER_IMAGE="$(docker image inspect --format '{{.Id}}' unicare-code-worker:local)"
```

설정 스크립트가 출력한 경로를 `UNICARE_ORCHESTRATOR_REPOSITORIES`, `UNICARE_ORCHESTRATOR_WORKDIR`에 지정한다. 제품 API와 Orchestrator를 실행할 때 같은 합성 정책을 읽고, 승인자·릴레이·Orchestrator 검토 토큰을 각각 설정한다. 로컬 제품 API에는 `UNICARE_ORCHESTRATOR_URL`도 설정한다. 가상 고객 A를 준비하려면 P1의 합성 seed를 실행한다.

현재 프로필은 합성 저장소에서 명시적으로 공유가 허용된 순수 Python 파일 1개와 등록된 함수 테스트만 처리한다. 파일·과업·검증 조건은 승인 해시에 묶인다. Docker 테스트를 모두 통과한 결과만 사람 검토에 넘어간다. Codex에는 작업 지시와 해당 파일만 전달한다. Docker에는 호스트 파일과 네트워크를 제공하지 않는다. 검토 브랜치는 설정한 로컬 bare 저장소에 생긴다.
