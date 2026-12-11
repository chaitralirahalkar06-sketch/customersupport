pipeline {
    agent any

    environment {
        IMAGE_NAME = 'supportsphere'
        PYTHON_VERSION = '3.11'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Install Dependencies') {
            steps {
                sh '''
                    python3 --version
                    python3 -m venv .jenkins-venv
                    . .jenkins-venv/bin/activate
                    pip install --upgrade pip
                    pip install -r backend/requirements.txt
                '''
            }
        }

        stage('Run Tests') {
            steps {
                sh '''
                    . .jenkins-venv/bin/activate
                    python -m pytest -v
                '''
            }
        }

        stage('Build Docker Image') {
            steps {
                sh '''
                    docker build -t supportsphere:${BUILD_NUMBER} .
                '''
            }
        }
    }

    post {
        success {
            echo 'SupportSphere CI pipeline completed successfully.'
        }

        failure {
            echo 'SupportSphere CI pipeline failed. Check the console output.'
        }
    }
}
