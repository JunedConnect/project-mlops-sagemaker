# Kubernetes (KServe on kind)

- `sklearn-server/` - model server image, KServe's sklearn server with scikit-learn 1.9
- `transformer/` - looks up cards in the online Feature Store and applies the fraud cut-off
- `inference-ui/` - web page for sending transactions to the model
- `model.yml` - the InferenceService (model and transformer), loading the model from S3
- `inference-ui.yml` - Deployment and NodePort Service for the UI
- `prom-graf-values.yml` - settings for the Prometheus and Grafana chart
- `monitoring.yml` - PodMonitor so Prometheus collects the model's metrics
- `dashboard.yml` - Grafana dashboard for the model, loaded by Grafana automatically
- `kind-config.yaml` - kind cluster with localhost ports for the UI and monitoring
- `Makefile` - `make all` sets everything up

## References

### Installing KServe (`Makefile`)

- [Dependencies for Knative mode](https://kserve.github.io/website/docs/install/dependencies#knative-mode-dependencies)
- [Installing KServe with Helm](https://kserve.github.io/website/docs/install/kserve-install)

### Model server (`sklearn-server/`)

- [Model serving frameworks](https://kserve.github.io/website/docs/model-serving/predictive-inference/frameworks/overview)
- [Scikit-learn models](https://kserve.github.io/website/docs/model-serving/predictive-inference/frameworks/sklearn)
- [sklearn server source code (v0.22.0-rc1)](https://github.com/kserve/kserve/tree/v0.22.0-rc1/python/sklearnserver)
- [ServingRuntime](https://kserve.github.io/website/docs/concepts/resources/servingruntime)

### Model storage (`model.yml`)

- [Storage overview](https://kserve.github.io/website/docs/model-serving/storage/overview)
- [S3](https://kserve.github.io/website/docs/model-serving/storage/providers/s3)

### Transformer (`transformer/`)

- [Custom transformer](https://kserve.github.io/website/docs/model-serving/predictive-inference/transformers/custom-transformer)
- [Feature store example with Feast](https://kserve.github.io/website/docs/model-serving/predictive-inference/transformers/feast-feature-store)
- [Python SDK](https://kserve.github.io/website/docs/reference/python-runtime-sdk/python-runtime-sdk-api)

### Request logger (`model.yml`)

- [Store logs in blob storage](https://kserve.github.io/website/docs/model-serving/predictive-inference/logger/blob-storage-logger)

### Monitoring (`Makefile`, `prom-graf-values.yml`, `monitoring.yml`, `dashboard.yml`)

- [kube-prometheus-stack chart (96.9.3)](https://github.com/prometheus-community/helm-charts/tree/kube-prometheus-stack-96.9.3/charts/kube-prometheus-stack)
- [Grafana chart (15.5.2, used inside kube-prometheus-stack)](https://github.com/grafana-community/helm-charts/tree/grafana-15.5.2/charts/grafana)
- [KServe Prometheus metrics (preprocess, predict, postprocess timings)](https://kserve.github.io/website/docs/model-serving/predictive-inference/observability/prometheus-metrics)
- [PodMonitor API (prometheus-operator v0.96.0)](https://github.com/prometheus-operator/prometheus-operator/blob/v0.96.0/Documentation/api-reference/api.md#monitoring.coreos.com/v1.PodMonitor)
- [Grafana dashboards from ConfigMaps (Grafana chart 15.5.2)](https://github.com/grafana-community/helm-charts/blob/grafana-15.5.2/charts/grafana/README.md#sidecar-for-dashboards)

### kind cluster (`kind-config.yaml`)

- [Extra port mappings (NodePorts on localhost)](https://kind.sigs.k8s.io/docs/user/configuration/#extra-port-mappings)

### Sending requests

- [V2 protocol](https://kserve.github.io/website/docs/concepts/architecture/data-plane/v2-protocol)
- [Swagger UI](https://kserve.github.io/website/docs/getting-started/swagger-ui)
