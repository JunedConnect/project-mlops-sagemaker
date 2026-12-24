# Option: your own ServingRuntime instead of the Helm override

**Current setup:** KServe's built-in sklearn runtime is pointed at our image with Helm
(`kind/helm-values/kserve-values.yml` and `eks/helm-values/kserve-values.yml`, used by `install-kserve` in the Makefile),
and the model picks it automatically from `modelFormat: sklearn`.

**The alternative:** write your own runtime as a YAML file and name it in `model.yml`.
Then the image and its settings live in the repo instead of in Helm flags, and the
built-in runtimes don't need installing.

## Example

`runtime.yml`, a minimal runtime for our image:

```yaml
apiVersion: serving.kserve.io/v1alpha1
kind: ServingRuntime
metadata:
  name: sklearn-1-9
  namespace: model
spec:
  annotations:
    prometheus.kserve.io/port: '8080'
    prometheus.kserve.io/path: "/metrics"
  supportedModelFormats:
    - name: sklearn
      version: "1"
  protocolVersions:
    - v1
  containers:
    - name: kserve-container
      image: sklearnserver-1-9:local
      args:
        - --model_name={{.Name}}
        - --model_dir=/mnt/models
        - --http_port=8080
      env:
        - name: PREDICT_PROBA
          value: "true"
```

- `{{.Name}}` is filled in by KServe with the InferenceService name.
- The three args are needed: the model name used in the URL, where the model files are, and the port.
- The two annotations tell KServe where the server's Prometheus metrics are, copied from the built-in runtime.

Then in `model.yml`, under `predictor.model`, add `runtime: sklearn-1-9`
(and `PREDICT_PROBA` can be removed there, as the runtime sets it).
Apply `runtime.yml` before `model.yml`.

## Links

- What a ServingRuntime is, and how a model picks one: <https://kserve.github.io/website/docs/concepts/resources/servingruntime>
- Scikit-learn on KServe (their example names `runtime: kserve-sklearnserver`): <https://kserve.github.io/website/docs/model-serving/predictive-inference/frameworks/sklearn>
- KServe's built-in sklearn runtime (v0.22.0-rc1): <https://github.com/kserve/kserve/blob/v0.22.0-rc1/config/runtimes/kserve-sklearnserver.yaml>
- KServe's built-in runtimes to copy from: `helm template x oci://ghcr.io/kserve/charts/kserve-runtime-configs --version v0.22.0-rc1 --set kserve.servingruntime.enabled=true`
