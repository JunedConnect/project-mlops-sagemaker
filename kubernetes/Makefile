# Every command ends in the cluster it's for, and switches kubectl to that cluster first.
#
#   make kind                 creates the kind cluster and deploys everything
#   make deploy-kind          deploys the model from MODEL_STAGE and the UI
#   make deploy-shadow-kind   deploys the Staging model as a shadow
#   make remove-shadow-kind   removes the shadow
#
#   make eks                  sets up the EKS cluster that Terraform made
#   make deploy-eks           deploys the model from MODEL_STAGE and the UI
#   make deploy-shadow-eks    deploys the Staging model as a shadow
#   make remove-shadow-eks    removes the shadow
#   make destroy-eks          removes everything, run it before Terraform deletes the cluster
#
# One step on its own works too, e.g. make install-monitoring-kind

CLUSTER = mlops-sagemaker
EKS_CLUSTER = mlops-sagemaker-dev
REGION = eu-west-2

MODEL_GROUP = mlops-sagemaker-dev
MODEL_STAGE = Production

KSERVE_VERSION = v0.22.0-rc1
KUBE_PROMETHEUS_STACK_VERSION = 96.9.3
CERT_MANAGER_VERSION = v1.22.0
EXTERNAL_DNS_VERSION = 1.24.0

.PHONY: kind eks create-kind delete-kind use-kind use-eks build-images-kind aws-secret-kind deploy-kind deploy-shadow-kind install-cert-manager-eks install-external-dns-eks deploy-eks deploy-shadow-eks destroy-eks

kind: create-kind install-dependencies-kind install-kserve-kind install-monitoring-kind build-images-kind aws-secret-kind deploy-kind

eks: install-cert-manager-eks install-dependencies-eks install-external-dns-eks install-kserve-eks install-monitoring-eks

use-kind:
	kubectl config use-context kind-$(CLUSTER)

use-eks:
	aws eks update-kubeconfig --name $(EKS_CLUSTER) --region $(REGION) --alias eks-$(CLUSTER)


# ---- Both clusters ("%" is kind or eks) ----

# KServe's script, which installs cert-manager, Istio and Knative Serving with Helm
# https://kserve.github.io/website/docs/install/dependencies#knative-mode-dependencies
# ISTIOD_EXTRA_ARGS is added to its Istio install. The setting puts "-shadow" on the name of a copy, for base/router.yml
install-dependencies-%: use-%
	curl -fsSL https://github.com/kserve/kserve/releases/download/$(KSERVE_VERSION)/kserve-knative-mode-dependency-install.sh | \
	ISTIOD_EXTRA_ARGS="--set-string pilot.env.DISABLE_SHADOW_HOST_SUFFIX=false" bash

# https://kserve.github.io/website/docs/install/kserve-install
# The sklearn server uses our own image (docker-images/sklearn-server/Dockerfile), named in helm-values/kserve-values.yml
install-kserve-%: use-%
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
		--values $*/helm-values/kserve-values.yml \
		--wait

# On kind: Grafana http://localhost:3000, Prometheus http://localhost:9090, Alertmanager http://localhost:9093
# Grafana user is admin, password from: kubectl get secret -n monitor prom-graf-grafana -o jsonpath='{.data.admin-password}' | base64 -d
install-monitoring-%: use-%
	helm install prom-graf oci://ghcr.io/prometheus-community/charts/kube-prometheus-stack \
		--version $(KUBE_PROMETHEUS_STACK_VERSION) \
		--namespace monitor \
		--create-namespace \
		--values $*/helm-values/prom-graf-values.yml \
		--wait

remove-shadow-%: use-%
	kubectl delete -k $*/shadow/ --ignore-not-found


# ---- Only kind ----

create-kind:
	kind create cluster --config kind/kind-config.yaml

delete-kind:
	kind delete cluster --name $(CLUSTER)

# Deletes the running pods at the end, so they come back with the new images
build-images-kind: use-kind
	docker build -t sklearnserver-1-9:local ../docker-images/sklearn-server/
	docker build -t fraud-transformer:local -f ../docker-images/transformer/Dockerfile ..
	docker build -t inference-ui:local ../docker-images/inference-ui/
	kind load docker-image sklearnserver-1-9:local --name $(CLUSTER)
	kind load docker-image fraud-transformer:local --name $(CLUSTER)
	kind load docker-image inference-ui:local --name $(CLUSTER)
	kubectl delete pods --all -n model
	kubectl delete pods --all -n inference-ui

aws-secret-kind: .env use-kind
	kubectl get namespace model || kubectl create namespace model
	kubectl delete secret aws-credentials -n model --ignore-not-found
	kubectl create secret generic aws-credentials -n model --from-env-file=.env

# Only uses the AWS keys in .env, never your own login. Open http://localhost:8080
deploy-kind: .env use-kind
	unset AWS_PROFILE AWS_SESSION_TOKEN && \
	export AWS_SHARED_CREDENTIALS_FILE=/dev/null AWS_CONFIG_FILE=/dev/null && \
	set -a && . ./.env && set +a && \
	$(find-model) && \
	$(call write-model,kind)
	kubectl apply -k kind/
	$(call wait-for-model,fraud-model)
	kubectl rollout status deployment/inference-ui -n inference-ui --timeout=120s

# Run deploy-kind first
deploy-shadow-kind: MODEL_STAGE = Staging
deploy-shadow-kind: .env use-kind
	unset AWS_PROFILE AWS_SESSION_TOKEN && \
	export AWS_SHARED_CREDENTIALS_FILE=/dev/null AWS_CONFIG_FILE=/dev/null && \
	set -a && . ./.env && set +a && \
	$(find-model) && \
	$(call write-model,kind/shadow)
	kubectl apply -k kind/shadow/
	$(call wait-for-model,fraud-model-shadow)


# ---- Only EKS ----

# Has to run before install-dependencies-eks, which skips cert-manager if it's already installed
install-cert-manager-eks: use-eks
	helm install cert-manager oci://quay.io/jetstack/charts/cert-manager \
		--version $(CERT_MANAGER_VERSION) \
		--namespace cert-manager \
		--create-namespace \
		--values eks/helm-values/cert-manager-values.yml \
		--wait

# Needs Istio, so it runs after install-dependencies-eks. Makes a Route 53 record for each address in eks/istio.yml
# https://github.com/kubernetes-sigs/external-dns/tree/external-dns-helm-chart-1.24.0/charts/external-dns
install-external-dns-eks: use-eks
	helm install external-dns external-dns \
		--repo https://kubernetes-sigs.github.io/external-dns \
		--version $(EXTERNAL_DNS_VERSION) \
		--namespace external-dns \
		--create-namespace \
		--values eks/helm-values/external-dns-values.yml \
		--wait

# Uses your own AWS login
deploy-eks: use-eks
	$(find-model) && \
	$(call write-model,eks)
	kubectl apply -k eks/
	$(call wait-for-model,fraud-model)
	kubectl rollout status deployment/inference-ui -n inference-ui --timeout=120s

# Run deploy-eks first. To test a different transformer: make deploy-shadow-eks TRANSFORMER_TAG=<tag>
deploy-shadow-eks: MODEL_STAGE = Staging
deploy-shadow-eks: use-eks
	$(find-model) && \
	$(call write-model,eks/shadow)
	TAG=$(or $(TRANSFORMER_TAG),$$(sed -n '\|newName: .*/fraud-transformer$$|{n;s|.*newTag: ||p}' eks/kustomization.yml)) && \
	sed -i "s|newTag: .*|newTag: $$TAG|" eks/shadow/kustomization.yml
	kubectl apply -k eks/shadow/
	$(call wait-for-model,fraud-model-shadow)

# ExternalDNS checks every minute, so it gets 90 seconds to delete the Route 53 records before it's removed.
# Istio goes after it, because ExternalDNS reads its addresses from Istio. Removing Istio's gateway deletes the load balancer.
destroy-eks: use-eks
	kubectl delete -k eks/ --ignore-not-found || true
	helm uninstall prom-graf --namespace monitor --ignore-not-found
	helm uninstall kserve-runtime-configs kserve-resources kserve-crd --namespace kserve --ignore-not-found
	sleep 90
	helm uninstall external-dns --namespace external-dns --ignore-not-found
	helm uninstall istio-ingressgateway --namespace istio-system --ignore-not-found --wait
	curl -fsSL https://github.com/kserve/kserve/releases/download/$(KSERVE_VERSION)/kserve-knative-mode-dependency-install.sh | bash -s -- --uninstall


# ---- Steps shared by the deploy commands above ----

# Each "define" is a named group of lines, so the four deploy commands don't have to repeat them.

# Finds the Active model version in MODEL_STAGE. Its S3 path goes into storageUri,
# the logger writes to logs/ in its bucket, and its threshold comes from its evaluation.json.
define find-model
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
	--query "ModelMetrics.ModelQuality.Statistics.S3Uri" --output text) - | jq '.threshold | tostring')
endef

# Writes the model's values into the cluster's kustomization.yml, so git shows which model is live.
# Each line finds the path and changes the value on the line below it.
define write-model
sed -i \
	-e "\|path: /spec/predictor/model/storageUri|{n;s|value: .*|value: $$MODEL_URI|}" \
	-e "\|path: /spec/predictor/logger/url|{n;s|value: .*|value: $$LOG_URL|}" \
	-e "\|path: /spec/predictor/logger/storage/path|{n;s|value: .*|value: v$$MODEL_VERSION|}" \
	-e "\|path: /spec/transformer/containers/0/env/1/value|{n;s|value: .*|value: $$THRESHOLD|}" \
	$(1)/kustomization.yml
endef

# Gives KServe a few seconds to notice the change. --for=condition=Ready gets stuck if the model is the same as before
define wait-for-model
sleep 10
kubectl wait --for=jsonpath='{.status.conditions[?(@.type=="Ready")].status}'=True inferenceservice/$(1) -n model --timeout=300s
endef

