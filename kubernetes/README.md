# Kubernetes (KServe on kind and EKS)

- `Makefile` - every command, for both clusters. `make kind` or `make eks` sets a cluster up
- `base/` - everything both clusters share
  - `model.yml` - the InferenceService (model and transformer), loading the model from S3
  - `router.yml` - tells Istio to send each payment from the UI to the live model, and a copy to the shadow
  - `inference-ui.yml` - Deployment for the UI, and permission for it to read if each model is ready
  - `monitoring.yml` - PodMonitor so Prometheus collects the metrics of the live model and the shadow
  - `dashboard.yml` - Grafana dashboard with a dropdown for Production or Shadow, loaded by Grafana automatically
- `base-shadow/` - the shadow, a second InferenceService that runs the Staging model
- `kind/` and `eks/` - only what is different on that cluster
  - `kustomization.yml` - starts from `base/` and adds what is different on that cluster, including the live model (written by `make deploy-kind` or `make deploy-eks`, and by the `deploy-model-eks-prod` workflow for EKS)
  - `shadow/kustomization.yml` - starts from `base-shadow/` and adds what is different on that cluster, including the Staging model (written by `make deploy-shadow-kind` or `make deploy-shadow-eks`, and by the `deploy-model-eks-shadow` workflow for EKS)
  - `inference-ui-service.yml` - the UI's Service, a localhost port on kind and internal only on EKS
  - `helm-values/kserve-values.yml` - which model server image KServe uses
  - `helm-values/prom-graf-values.yml` - settings for the Prometheus and Grafana chart
  - `kind/kind-config.yaml` - kind cluster with localhost ports for the UI and monitoring
  - `eks/github-access.yml` - what the GitHub Actions workflows are allowed to change on the cluster
  - `eks/istio.yml`, `eks/certificate.yml` and `eks/clusterissuer.yml` - web addresses and HTTPS

The images are in [`docker-images/`](../docker-images):

- `sklearn-server/` - model server image, KServe's sklearn server with scikit-learn 1.9
- `transformer/` - looks up cards in the online Feature Store and decides if the score counts as fraud
- `inference-ui/` - web page for sending transactions to the model

To see what a cluster would get without applying it: `kubectl kustomize kind/` or `kubectl kustomize eks/`

## References

### Installing KServe (`Makefile`)

- [Dependencies for Knative mode](https://kserve.github.io/website/docs/install/dependencies#knative-mode-dependencies)
- [Installing KServe with Helm](https://kserve.github.io/website/docs/install/kserve-install)

### Model server (`docker-images/sklearn-server/`)

- [Model serving frameworks](https://kserve.github.io/website/docs/model-serving/predictive-inference/frameworks/overview)
- [Scikit-learn models](https://kserve.github.io/website/docs/model-serving/predictive-inference/frameworks/sklearn)
- [sklearn server source code (v0.22.0-rc1)](https://github.com/kserve/kserve/tree/v0.22.0-rc1/python/sklearnserver)
- [ServingRuntime](https://kserve.github.io/website/docs/concepts/resources/servingruntime)
- [Using your own ServingRuntime instead](../docker-images/sklearn-server/own-runtime.md)

### Image access on EKS (`terraform/modules/podidentity/main.tf`)

Knative's controller looks up the model and transformer images in ECR before it starts them, so it needs its own role to read from ECR. Without it, the model fails with `failed to resolve image to digest`.

- [Tag resolution (Knative 1.21)](https://github.com/knative/docs/blob/release-1.21/docs/versioned/serving/tag-resolution.md)

### Model storage (`base/model.yml`)

- [Storage overview](https://kserve.github.io/website/docs/model-serving/storage/overview)
- [S3](https://kserve.github.io/website/docs/model-serving/storage/providers/s3)

### Transformer (`docker-images/transformer/`)

- [Custom transformer](https://kserve.github.io/website/docs/model-serving/predictive-inference/transformers/custom-transformer)
- [Feature store example with Feast](https://kserve.github.io/website/docs/model-serving/predictive-inference/transformers/feast-feature-store)
- [Python SDK](https://kserve.github.io/website/docs/reference/python-runtime-sdk/python-runtime-sdk-api)
- [Looking up a card (GetRecord)](https://docs.aws.amazon.com/sagemaker/latest/APIReference/API_feature_store_GetRecord.html)

### Autoscaling (`base/model.yml`)

- [Autoscaling with Knative](https://kserve.github.io/website/docs/model-serving/predictive-inference/autoscaling/kpa-autoscaler)

### Request logger (`base/model.yml`, `base-shadow/model.yml`)

- [Store logs in blob storage](https://kserve.github.io/website/docs/model-serving/predictive-inference/logger/blob-storage-logger)
- [Send logs to an address (how the shadow's answers reach the UI)](https://kserve.github.io/website/docs/model-serving/predictive-inference/logger/basic-logger)

### Shadow deployment (`base/router.yml`)

The UI only sends a payment once, and Istio makes the copy. Istio adds `-shadow` to the end of the host name on every copy, regardless of what the models are called. The second VirtualService picks up that name and sends the copy to the shadow. This is turned off in newer versions of Istio, so the `make install-dependencies-kind` and `make install-dependencies-eks` commands turn it on when they install Istio (`DISABLE_SHADOW_HOST_SUFFIX=false`). Without it, every payment goes to the live model twice.

- [How a payment reaches the Production model and the shadow model, step by step](base/router.md)
- [Traffic mirroring (Istio 1.31)](https://istio.io/v1.31/docs/tasks/traffic-management/mirroring/)
- [VirtualService fields, such as `hosts`, `match`, `rewrite` and `mirror` (Istio 1.31)](https://istio.io/v1.31/docs/reference/config/networking/virtual-service/)

### Monitoring (`Makefile`, `helm-values/prom-graf-values.yml`, `base/monitoring.yml`, `base/dashboard.yml`)

- [kube-prometheus-stack chart (96.9.3)](https://github.com/prometheus-community/helm-charts/tree/kube-prometheus-stack-96.9.3/charts/kube-prometheus-stack)
- [Grafana chart (15.5.2, used inside kube-prometheus-stack)](https://github.com/grafana-community/helm-charts/tree/grafana-15.5.2/charts/grafana)
- [KServe Prometheus metrics (preprocess, predict, postprocess timings)](https://kserve.github.io/website/docs/model-serving/predictive-inference/observability/prometheus-metrics)
- [PodMonitor API (prometheus-operator v0.96.0)](https://github.com/prometheus-operator/prometheus-operator/blob/v0.96.0/Documentation/api-reference/api.md#monitoring.coreos.com/v1.PodMonitor)
- [Grafana dashboards from ConfigMaps (Grafana chart 15.5.2)](https://github.com/grafana-community/helm-charts/blob/grafana-15.5.2/charts/grafana/README.md#sidecar-for-dashboards)

### kind cluster (`kind/kind-config.yaml`)

- [Extra port mappings (NodePorts on localhost)](https://kind.sigs.k8s.io/docs/user/configuration/#extra-port-mappings)

### Sending requests

- [V1 protocol](https://kserve.github.io/website/docs/concepts/architecture/data-plane/v1-protocol)
