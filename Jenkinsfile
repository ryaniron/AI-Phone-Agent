@Library('pipeline-library') _
skipRemainingStages = false

def deployEnvironments = ['', 'qa', 'production'].join('\n')

pipeline {
    agent any
    parameters {
            choice(name: 'NAMESPACE',
               choices: deployEnvironments,
               description: 'Choose the Environment to deploy.'
            )
    }

    options {
        disableConcurrentBuilds()
    }

    stages {
        stage ('Prepare ENV Variables') {
            steps {
                script {
                    shortCommit = sh(returnStdout: true, script: "git log -n 1 --pretty=format:'%h'").trim()
                    product = "voice-agent"
                    backends = ['voice-agent-inbound', 'voice-agent-outbound', 'voice-agent-event-processor']
                    if (BRANCH_NAME.contains('release')) {
                        TAG = BRANCH_NAME.split('-')[1] + "_" + "${shortCommit}"
                    } else {
                        TAG = "${shortCommit}"
                    }
                    //Checking if we need to build an image. It could already exist.
                    env.IF_IMAGE_EXISTS = sh(returnStdout: true, script: "gcloud container images list-tags gcr.io/hwyhaul-backend/${product} --filter=${TAG} --format=json").trim()

                    if (env.IF_IMAGE_EXISTS == "[]"){
                        BUILD_NEED = true
                    } else {
                        BUILD_NEED = false
                    }
                }
            }
        }

        stage('Build image'){
            when {
                expression { BUILD_NEED == true };
            }
            steps {
                build_image("${product}")
            }
        }

        stage ('Deploy'){
            steps {
                dir ('infra'){
                    script {
                        git credentialsId: '0dd102f4-43c8-4fa0-b601-81a064e504dc', url: 'git@bitbucket.org:hwyhaul/infra.git'
                    }
                }
                script {
                    sh "kubectl apply -f infra/helm/microservice/values/${product}/${NAMESPACE}-secret.yaml"
                    //helmDeploy.helmDeploy "${NAMESPACE}", "${TAG}", "${product}"
                    for (backend in backends) {
                        helmDeploy.helmDeploy "${NAMESPACE}", "${TAG}", "${backend}"
                    }
                }
            }
        }
    }
}

void build_image(product) {
    // Clean up unnecessary Docker build cache and dangling images
    // sh "docker builder prune -f"
    // sh "docker image prune -f"

    sh "docker build  --no-cache -t ${product} -f devops/Dockerfile ."
    sh "docker tag ${product} gcr.io/hwyhaul-backend/${product}:latest"
    sh "docker tag ${product} gcr.io/hwyhaul-backend/${product}:${TAG}"
    sh "docker push gcr.io/hwyhaul-backend/${product}:latest"
    sh "docker push gcr.io/hwyhaul-backend/${product}:${TAG}"
}

void deploy(namespace, env, node, replicas, ingress, tag, allow_networks) {
    sh "sed -i -e \'s/latest/${TAG}/g\' ./devops/k8s/deployment.yaml"
    sh "sed -i \'s/\${ingress_name}/${ingress}/g\' ./devops/k8s/ingress.yaml"
    sh "sed -i \'s/\${replicas}/${replicas}/g\' ./devops/k8s/deployment.yaml"
    sh "sed -i \'s/\${node}/${node}/g\' ./devops/k8s/deployment.yaml"
    sh "sed -i \'s/\${namespace}/${namespace}/g\' ./devops/k8s/*.yaml"
    sh "sed -i \'s/\${environment}/${env}/g\' ./devops/k8s/*.yaml"
    sh "sed -i \'s/\${allow_networks}/${allow_networks}/g\' ./devops/k8s/ingress.yaml"

    sh "cat ./devops/k8s/deployment.yaml"

    sh "kubectl apply -f ./devops/k8s/env/${namespace}/secret.yaml"
    sh "kubectl apply -f ./devops/k8s/service.yaml"
    sh "kubectl apply -f ./devops/k8s/deployment.yaml"
    sh "kubectl apply -f ./devops/k8s/ingress.yaml"
}