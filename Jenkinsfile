pipeline {
    agent { label 'unicare-local' }
    options { disableConcurrentBuilds() }
    stages {
        stage('Verify') {
            steps {
                sh '''
                    set -eu
                    python3 scripts/check_package.py
                    python3 -m venv .venv
                    .venv/bin/python -m pip install --require-hashes -r apps/api/requirements.lock
                    .venv/bin/python -m pytest apps/api/tests orchestrator/tests
                    npm --prefix apps/web ci
                    npm --prefix apps/web run build
                    cd collectors
                    go test ./...
                '''
            }
        }
        stage('Disposable DB integration') {
            environment {
                UNICARE_TEST_DATABASE_URL = credentials('unicare-ci-product-database')
                UNICARE_TEST_ORCHESTRATOR_DB = credentials('unicare-ci-orchestrator-database')
            }
            steps {
                sh '''
                    set -eu
                    UNICARE_DATABASE_URL="$UNICARE_TEST_DATABASE_URL" .venv/bin/python -m alembic upgrade head
                    .venv/bin/python -m pytest apps/api/tests orchestrator/tests
                '''
            }
        }
        stage('Build release input') {
            when { branch 'main' }
            steps {
                sh 'python3 infra/ci/archive_release.py .ci-out'
                archiveArtifacts artifacts: '.ci-out/*', fingerprint: true
            }
        }
    }
}
