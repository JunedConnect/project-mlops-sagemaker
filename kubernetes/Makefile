CLUSTER = mlops-sagemaker

SKLEARN_IMAGE = sklearnserver-1-9
UI_IMAGE = inference-ui
TRANSFORMER_IMAGE = fraud-transformer
IMAGE_TAG = local

MODEL_GROUP = mlops-sagemaker-dev
MODEL_STAGE = Development

KSERVE_VERSION = v0.22.0-rc1
MONITORING_VERSION = 96.9.3

-include .env
export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION
export AWS_SHARED_CREDENTIALS_FILE = /dev/null
export AWS_CONFIG_FILE = /dev/null
unexport AWS_PROFILE AWS_SESSION_TOKEN

.PHONY: all create-cluster install-dependencies install-kserve build-images aws-secret deploy-model deploy-ui install-monitoring delete-cluster

all: create-cluster install-dependencies install-kserve install-monitoring build-images aws-secret deploy-model deploy-ui

create-cluster:
	kind create cluster --config kind-config.yaml

# Cert-manager, Istio and Knative Serving
# https://kserve.github.io/website/docs/install/dependencies#knative-mode-dependencies
install-dependencies:
	curl -fsSL https://github.com/kserve/kserve/releases/download/$(KSERVE_VERSION)/kserve-knative-mode-dependency-install.sh | bash

# https://kserve.github.io/website/docs/install/kserve-install
# The sklearn server uses our own image (sklearn-server/Dockerfile), built in "make build-images"
install-kserve:
	helm install kserve-crd oci://ghcr.io/kserve/charts/kserve-crd \
		--version $(KSERVE_VERSION) \
		--namespace kserve \
		--create-namespace
	helm install kserve-resources oci://ghcr.io/kserve/charts/kserve-resources \
		--version $(KSERVE_VERSION) \
		--namespace kserve \
		--set kserve.controller.deploymentMode=Knative \
		--wait
	helm install kserve-runtime-configs oci://ghcr.io/kserve/charts/kserve-runtime-configs \
		--version $(KSERVE_VERSION) \
		--namespace kserve \
		--set kserve.servingruntime.enabled=true \
		--set kserve.servingruntime.sklearnserver.image=$(SKLEARN_IMAGE) \
		--set kserve.servingruntime.sklearnserver.tag=$(IMAGE_TAG) \
		--wait

build-images:
	docker build -t $(SKLEARN_IMAGE):$(IMAGE_TAG) sklearn-server/
	docker build -t $(TRANSFORMER_IMAGE):$(IMAGE_TAG) -f transformer/Dockerfile ..
	docker build -t $(UI_IMAGE):$(IMAGE_TAG) inference-ui/
	kind load docker-image $(SKLEARN_IMAGE):$(IMAGE_TAG) --name $(CLUSTER)
	kind load docker-image $(TRANSFORMER_IMAGE):$(IMAGE_TAG) --name $(CLUSTER)
	kind load docker-image $(UI_IMAGE):$(IMAGE_TAG) --name $(CLUSTER)

aws-secret: .env
	kubectl get namespace model || kubectl create namespace model
	kubectl delete secret aws-credentials -n model --ignore-not-found
	kubectl create secret generic aws-credentials -n model --from-env-file=.env

# Deploys the Active model version in MODEL_STAGE. Its S3 path goes into storageUri,
# the logger writes to logs/ in its bucket, and its threshold comes from its evaluation.json.
deploy-model: .env
	ARN=$$(aws sagemaker search --resource ModelPackage --sort-by CreationTime --sort-order Descending \
		--search-expression '{"Filters": [{"Name": "ModelPackageGroupName", "Operator": "Equals", "Value": "$(MODEL_GROUP)"}, {"Name": "ModelLifeCycle.Stage", "Operator": "Equals", "Value": "$(MODEL_STAGE)"}, {"Name": "ModelLifeCycle.StageStatus", "Operator": "Equals", "Value": "Active"}]}' \
		--query "Results[0].ModelPackage.ModelPackageArn" --output text) && \
	if [ "$$ARN" = None ]; then echo "No model in $(MODEL_STAGE)"; exit 1; fi && \
	echo "Deploying $$ARN" && \
	export MODEL_URI=$$(aws sagemaker describe-model-package --model-package-name $$ARN \
		--query "InferenceSpecification.Containers[0].ModelDataUrl" --output text) && \
	export LOG_URL=$$(echo $$MODEL_URI | cut -d/ -f1-3)/logs && \
	export MODEL_VERSION=$${ARN##*/} && \
	export THRESHOLD=$$(aws s3 cp $$(aws sagemaker describe-model-package --model-package-name $$ARN \
		--query "ModelMetrics.ModelQuality.Statistics.S3Uri" --output text) - | jq -r .threshold) && \
	envsubst '$$MODEL_URI $$LOG_URL $$MODEL_VERSION $$THRESHOLD' < model.yml | kubectl apply -f -
	kubectl wait --for=condition=Ready inferenceservice/fraud-model -n model --timeout=300s

# Open http://localhost:8080
deploy-ui:
	kubectl apply -f inference-ui.yml
	kubectl rollout status deployment/inference-ui -n inference-ui --timeout=120s

# Grafana http://localhost:3000, Prometheus http://localhost:9090, Alertmanager http://localhost:9093
# Grafana user is admin, password from: kubectl get secret -n monitor prom-graf-grafana -o jsonpath='{.data.admin-password}' | base64 -d
install-monitoring:
	helm install prom-graf oci://ghcr.io/prometheus-community/charts/kube-prometheus-stack \
		--version $(MONITORING_VERSION) \
		--namespace monitor \
		--create-namespace \
		--values prom-graf-values.yml \
		--wait
	kubectl apply -f monitoring.yml -f dashboard.yml

delete-cluster:
	kind delete cluster --name $(CLUSTER)

# ALTERNATIVE TO THE INFERENCE UI: call the model directly through the Istio ingress gateway.
# Not needed if you use the inference UI. Run in your terminal (not part of this makefile):
# https://kserve.github.io/website/docs/install/kserve-install
#
#   INGRESS_GATEWAY_SERVICE=$(kubectl get svc --namespace istio-system --selector="app=istio-ingressgateway" --output jsonpath='{.items[0].metadata.name}')
#   kubectl port-forward --namespace istio-system svc/${INGRESS_GATEWAY_SERVICE} 8081:80
#
# Then send requests with curl, e.g.:
#   curl -H "Host: fraud-model.model.example.com" -H "Content-Type: application/json" \
#     http://localhost:8081/v1/models/fraud-model:predict -d '{"instances": [{"category": ["grocery_pos"], ...}]}'
