# How a payment reaches the Production model and the shadow model

The UI sends each payment once. Istio sends it to the Production model, and sends a copy to the shadow model. The rules for this are in [`router.yml`](router.yml).

The answer from Production goes back to the UI. Istio ignores the answer to the copy, so a slow or failing shadow does not change what the UI gets back. The shadow's logger sends its answer to the UI separately, which shows it in its own box.

## The whole journey

Each box is a VirtualService, an Istio rule that says where a request goes next.

```
                                   UI
                                    │
                                    ▼
                   ┌─────────────────────────────────┐
                   │      1. fraud-model-router      │
                   │          managed by us          │
                   └─────────────────────────────────┘
                                    │
                 ┌──────────────────┴───────────────────┐
                 │                                      │
              PAYMENT                                 COPY
                 │                                      │
                 │                                      ▼
                 │                     ┌─────────────────────────────────┐
                 │                     │  3A. fraud-model-router-shadow  │
                 │                     │          managed by us          │
                 │                     └─────────────────────────────────┘
                 │                                      │
                 ▼                                      ▼
┌─────────────────────────────────┐    ┌─────────────────────────────────┐
│         2A. fraud-model         │    │      3B. fraud-model-shadow     │
│         managed by KServe       │    │         managed by KServe       │
└─────────────────────────────────┘    └─────────────────────────────────┘
                 │                                      │
                 ▼                                      ▼
┌─────────────────────────────────┐    ┌─────────────────────────────────┐
│         2B. fraud-model-        │    │     3C. fraud-model-shadow-     │
│       transformer-ingress       │    │       transformer-ingress       │
│        managed by Knative       │    │        managed by Knative       │
└─────────────────────────────────┘    └─────────────────────────────────┘
                 │                                      │
                 ▼                                      ▼
      Production transformer                   Shadow transformer
                 │                                      │
                 ▼                                      ▼
         PRODUCTION MODEL                         SHADOW MODEL
```

Each box changes the host name and sends the request back to Istio, and the next box is the one listening for that name. The last box sends it to the transformer, which calls the model.

The numbers match the headings below: **1** is where every payment starts, **2A** and **2B** take it to the Production model, and **3A**, **3B** and **3C** take the copy to the shadow model.

We only manage the two boxes in `router.yml` (1 and 3A). KServe and Knative create and update the others when a model is deployed.

## The words in a VirtualService

A web address has two parts, and a VirtualService can check or change both:

```
http://knative-local-gateway.istio-system.svc.cluster.local/v1/models/fraud-model:predict
       └──────────────────── host name ───────────────────┘└──────────── path ──────────┘
```

| Word | Meaning |
|---|---|
| `hosts` | The host name this VirtualService listens for |
| `match: uri` | Only use this rule for this path |
| `rewrite: authority` | Change the host name |
| `rewrite: uri` | Change the path |
| `route` | Where to send the request next |
| `mirror` | Where to send a copy of it |

In every step below, `knative-local-gateway` under `route` or `mirror` means "send it back to Istio", where the next VirtualService picks it up. The examples only show the lines that matter.

## Where every payment starts

### VirtualService 1: `fraud-model-router` (managed by us)

The UI calls the address above, which matches both the host name and the path here. This changes the host name to Production's, sends the payment on, and makes the copy. The path stays the same.

```yaml
hosts:    # what the UI calls
  - knative-local-gateway.istio-system.svc.cluster.local
http:
  - match:
      - uri:
          prefix: /v1/models/fraud-model:predict
    rewrite:    # the new host name, which 2A listens for
      authority: fraud-model.model.svc.cluster.local
    route:    # the payment goes back to Istio, then to 2A
      - destination:
          host: knative-local-gateway.istio-system.svc.cluster.local
    mirror:    # the copy goes back to Istio, then to 3A
      host: knative-local-gateway.istio-system.svc.cluster.local
```

## The Production model

### VirtualService 2A: `fraud-model` (managed by KServe)

Changes the host name to the transformer's. `set: Host` does the same job as `rewrite: authority`.

```yaml
hosts:
  - fraud-model.model.svc.cluster.local
http:
  - headers:
      request:
        set:    # the new host name, which 2B listens for
          Host: fraud-model-transformer.model.svc.cluster.local
    route:    # back to Istio, then to 2B
      - destination:
          host: knative-local-gateway.istio-system.svc.cluster.local
```

### VirtualService 2B: `fraud-model-transformer-ingress` (managed by Knative)

The last step for the payment. Instead of going back to Istio, it goes to `fraud-model-transformer-00001`, which is a normal Kubernetes Service with the Production transformer's pods behind it. The transformer then calls the Production model to get the score.

`00001` is the version. Knative changes it when a new version is deployed and ready.

```yaml
hosts:
  - fraud-model-transformer.model.svc.cluster.local
http:
  - route:    # to the Production transformer pods, not back to Istio
      - destination:
          host: fraud-model-transformer-00001.model.svc.cluster.local
```

## The shadow model

### Where the copy comes from

The UI never calls the shadow model. The copy is made by `mirror` in VirtualService 1:

1. The UI sends a payment, and VirtualService 1 changes its host name to `fraud-model.model.svc.cluster.local`
2. `mirror` makes a copy of that payment
3. Istio adds `-shadow` to the end of the copy's host name, which makes it `fraud-model.model.svc.cluster.local-shadow`
4. `mirror` sends the copy back to Istio, where VirtualService 3A is listening for exactly that name

### VirtualService 3A: `fraud-model-router-shadow` (managed by us)

Picks up the copy from VirtualService 1. The copy still has Production's path, so this changes both the host name and the path to the shadow model's.

```yaml
hosts:    # the name Istio gave the copy
  - fraud-model.model.svc.cluster.local-shadow
http:
  - match:
      - uri:
          prefix: /v1/models/fraud-model:predict
    rewrite:    # the new host name, which 3B listens for, and the new path
      authority: fraud-model-shadow.model.svc.cluster.local
      uri: /v1/models/fraud-model-shadow:predict
    route:    # back to Istio, then to 3B
      - destination:
          host: knative-local-gateway.istio-system.svc.cluster.local
```

### VirtualService 3B: `fraud-model-shadow` (managed by KServe)

Changes the host name to the shadow transformer's.

```yaml
hosts:
  - fraud-model-shadow.model.svc.cluster.local
http:
  - headers:
      request:
        set:    # the new host name, which 3C listens for
          Host: fraud-model-shadow-transformer.model.svc.cluster.local
    route:    # back to Istio, then to 3C
      - destination:
          host: knative-local-gateway.istio-system.svc.cluster.local
```

### VirtualService 3C: `fraud-model-shadow-transformer-ingress` (managed by Knative)

The last step for the copy. It goes to `fraud-model-shadow-transformer-00001`, which has the shadow transformer's pods behind it. The transformer then calls the shadow model, and its answer is sent to the shadow box in the UI.

```yaml
hosts:
  - fraud-model-shadow-transformer.model.svc.cluster.local
http:
  - route:    # to the shadow transformer pods, not back to Istio
      - destination:
          host: fraud-model-shadow-transformer-00001.model.svc.cluster.local
```

## Why the copy's name ends in `-shadow`

Istio adds `-shadow` to the end of the host name on every copy, whatever the models are called. It is only a coincidence that our model has the same word in its name:

| | Host name |
|---|---|
| The copy, named by Istio | `fraud-model.model.svc.cluster.local-shadow` |
| Our shadow model | `fraud-model-shadow.model.svc.cluster.local` |

Nothing in the cluster has the first name. VirtualService 3A changes it into the second one, so the copy can reach the shadow model.

Newer versions of Istio have this turned off, so the `Makefile` turns it on when it installs Istio (`DISABLE_SHADOW_HOST_SUFFIX=false`). Without it, the copy keeps Production's host name, and every payment goes to the Production model twice.

To see the whole of one that is running:

```bash
kubectl get virtualservice fraud-model -n model -o yaml
```
