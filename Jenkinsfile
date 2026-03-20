pipeline {
    agent any
    
    environment {
        PYTHON_VERSION = '3.10'
    }
    
    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }
        
        stage('Setup Environment') {
            steps {
                sh '''
                    # 安装 Python 依赖
                    pip3 install --upgrade pip
                    pip3 install buildozer cython
                    
                    # 配置 Git 镜像
                    git config --global url."https://ghproxy.com/https://github.com/".insteadOf "https://github.com/"
                    git config --global url."https://ghproxy.com/https://raw.githubusercontent.com/".insteadOf "https://raw.githubusercontent.com/"
                '''
            }
        }
        
        stage('Build APK') {
            steps {
                dir('hscodechecker_android') {
                    sh '''
                        # 清理之前的构建
                        rm -rf bin/
                        
                        # 构建 APK
                        buildozer android debug
                    '''
                }
            }
        }
        
        stage('Archive Artifacts') {
            steps {
                archiveArtifacts artifacts: 'hscodechecker_android/bin/*.apk', fingerprint: true
            }
        }
    }
    
    post {
        always {
            cleanWs()
        }
    }
}
