# Kubernetes (KServe on kind)

- `sklearn-server/` - model server image, KServe's sklearn server with scikit-learn 1.9
- `transformer/` - looks up cards in the online Feature Store and applies the fraud cut-off
- `inference-ui/` - web page for sending transactions to the model
- `model.yml` - the InferenceService (model and transformer), loading the model from S3
- `inference-ui.yml` - Deployment and NodePort Service for the UI
- `kind-config.yaml` - kind cluster with port 8080 for the UI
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

### Sending requests

- [V2 protocol](https://kserve.github.io/website/docs/concepts/architecture/data-plane/v2-protocol)
- [Swagger UI](https://kserve.github.io/website/docs/getting-started/swagger-ui)
