# Fraud Finder

This project demonstrates an **end-to-end MLOps platform** for detecting credit card fraud, using **Amazon SageMaker** to train the model and **KServe on Amazon EKS** to serve it. It covers the whole life cycle of a model, i.e. preparing the data, training, testing, releasing it, and checking that it still works well once it is live.

This architecture leverages **SageMaker Pipelines** for everything around the model, **Feature Store** so that training and live predictions use the same features, and **Prometheus and Grafana** to monitor the model once it is live. **Everything is declarative and repeatable**, from the infrastructure in Terraform to the pipelines in Python.

<br>

## Key Features

- **SageMaker Pipelines** - Three separate pipelines for data, training and drift detection
- **Feature Store** - Offline store for training and online store for looking up a card during a live payment
- **Model Comparison** - A new model has to beat the current one on the same test data before it can be released
- **Model Registry** - Every model version is kept, along with its scores and which stage it is in
- **Model Releases** - A model needs approval before it moves to Production, and can be rolled back to an older version
- **KServe** - Serves the model on Kubernetes with autoscaling, with a custom transformer sat in front of it
- **Drift Detection** - Checks for data drift, prediction drift, performance and concept drift
- **Model Monitoring** - Grafana dashboard showing how the model is performing live

<br>

## Architecture

![AD](https://raw.githubusercontent.com/JunedConnect/project-mlops-sagemaker/dev/images/architecture-diagram.png)

<br>

### The Life Cycle of a Model

This is how raw data becomes a live model, and how the model is checked afterwards:

![Data Flow](https://raw.githubusercontent.com/JunedConnect/project-mlops-sagemaker/dev/images/data-flow-diagram.png)

<br>

## The Pipelines

| Pipeline | Started by | Steps |
|----------|------------|-------|
| **Data** | A CSV being uploaded to S3 (via Lambda) | Clean → Ingest |
| **Training** | GitHub Actions | Load → Prepare → Train → Evaluate → Register |
| **Drift Detection** | GitHub Actions | Data and Prediction Drift → Performance and Concept Drift |

<br>

### Data Pipeline

When a CSV lands in `dataset/raw/` in the S3 bucket, a **Lambda** function starts the pipeline and tells it which file to use. The pipeline then:

1. Removes duplicates and any columns that are not needed (e.g. names and addresses), and stops if the data has something wrong with it (e.g. missing values)
2. Works out 13 features for each payment, such as the distance from home and how the amount compares with what the card normally spends
3. Writes each new payment to the **offline** store, and the latest details of each card to the **online** store

Payments that are already in the Feature Store are skipped, so uploading the same file again won't write anything twice.

<br>

### Training Pipeline

The model is a scikit-learn gradient boosting classifier, trained on the most recent 3 months of payments. The data is split by time (70% train, 20% validation, 10% test), so the model is always tested on payments that happened after the ones it learned from.

Once trained, the model has to get through two checks to become the Active model in Development:

1. It needs a PR-AUC of at least 0.8. If not, the pipeline fails and the model isn't registered
2. It has to beat the Active models in Development and Production. If it loses to either of them, it's registered as Rejected

The other models are scored again on the same test data, so it's a fair comparison. These are the scores for the latest model (version 4), on 22,986 test payments:

| Score | Result | Meaning |
|-------|--------|---------|
| **PR-AUC** | 0.939 | Overall score, which suits rare events like fraud |
| **Precision** | 91.4% | Of the payments it flagged, how many were fraud |
| **Recall** | 86.5% | Of the actual fraud, how much was caught (96 out of 111) |

<br>

### Releasing a New Model

A new model doesn't go live by itself. This is how it gets from training to Production:

![Model Release](https://raw.githubusercontent.com/JunedConnect/project-mlops-sagemaker/dev/images/model-release-diagram.png)

Each stage has one Active model at a time. These GitHub Actions workflows move it along, and they find the right version for you:

| Workflow | Option | What it does |
|----------|--------|--------------|
| **`promote-model-sagemaker-staging`** | `promote` | Moves the Development model to Staging |
| | `reject` | Marks the Staging model as Rejected |
| **`promote-model-sagemaker-prod`** | `promote` | Moves the Staging model to Production, and archives the previous one |
| | `rollback` | Brings back the most recently archived Production model, and marks the current one as Rejected |

`promote-model-sagemaker-prod` shows the version, its scores and which version it would replace, then waits for someone to approve it. After that, it runs `deploy-model-eks`, which updates the model on EKS and commits the change.

Staging doesn't run the model yet, so for now someone decides by looking at its scores.

`deploy-model-eks` can also be run by itself, e.g. to deploy the Development model and try it out. There is only one cluster, so this replaces the model that is running.

<br>

### Drift Detection Pipeline

KServe logs every request and response to S3. The pipeline compares these logs with the data that the model was trained and tested on.

| Check | Question | Counts as drift |
|-------|----------|-----------------|
| **Data drift** | Do the payments look different? | PSI above 0.25 for any feature |
| **Prediction drift** | Is the model answering differently? | PSI of the scores above 0.25, or the share of payments flagged doubles or halves |
| **Performance** | Is the model still right? | PR-AUC drops by more than 0.1 |
| **Concept drift** | Has fraud itself changed? | Performance dropped, but there is no data drift |

PSI measures how different two sets of data are, where 0 means they are the same.

To prove that the checks work, I sent the same week of payments (19,739 of them) to the model three times. Two of these were changed on purpose:

| What was sent | Data drift | Prediction drift | PR-AUC | Concept drift |
|---------------|------------|------------------|--------|---------------|
| Real payments | No | No | 0.960 | No |
| Every amount multiplied by 3 | Yes | Yes | 0.401 | Can't tell |
| Fraud labels moved to small payments | No | No | 0.005 | Likely |

The second one says "can't tell" because the data changed as well, which is probably why the performance dropped.

Nothing happens to the model by itself after this. Someone looks at the results and decides:
- **Train again** - If the payments or the fraud have changed, as the model needs to learn from newer data
- **Roll back** - If the problem started with a new model, and the previous one was working well

<br>

## How a Payment is Checked

1. The **Inference UI** sends the payment to the model's address inside the cluster
2. The **transformer** looks up the card in the online Feature Store and works out the 13 features
3. The **model** gives the payment a fraud score
4. The **transformer** decides if it is fraud. Anything above a set score counts as fraud, and that score is chosen during training

The model and the transformer each scale between 1 and 3 pods, depending on how many requests they are handling at once.

<br>

## Directory Structure

```
./
├── .github/
│   └── workflows/                 # CI/CD pipelines
├── docker-images/
│   ├── inference-ui/              # Web page for sending payments to the model
│   ├── sklearn-server/            # KServe's model server with scikit-learn 1.9
│   └── transformer/               # Looks up the card's spending history
├── images/                        # Diagrams (open the PNGs in draw.io to edit them)
├── kubernetes/
│   ├── base/                      # What both clusters share (model, UI, monitoring dashboard)
│   ├── eks/                       # Only what's different on EKS
│   ├── kind/                      # Only what's different on kind
│   └── Makefile                   # Commands for both clusters
├── model/
│   ├── pipeline/                  # Defines the three SageMaker pipelines
│   └── src/
│       ├── data/                  # Data pipeline steps
│       ├── training/              # Training pipeline steps
│       ├── drift_detection/       # Drift checks, and the script that sends payments
│       └── load_test/             # Locust load test
└── terraform/
    ├── lambda/                    # Function that starts the data pipeline
    ├── modules/                   # Terraform modules
    └── [terraform files]          # Root Terraform (.tf) files
```

There is more detail on the Kubernetes side in [`kubernetes/README.md`](kubernetes/README.md).

<br>

## Getting Started

Everything you need to run this yourself is in [`INSTRUCTIONS.md`](INSTRUCTIONS.md):

- **Setting it up** - What you need, what to configure and the deployment steps, on EKS or locally with kind
- **Using it** - Checking a payment with the web page or the API, checking for drift and running a load test
- **Removing it** - How to delete everything afterwards

<br>

## How It Looks

|Here's what it will look like:|
|-------|
|Inference UI:|
| *Screenshot coming soon* |
|Grafana Dashboard:|
| *Screenshot coming soon* |
|SageMaker Training Pipeline:|
| *Screenshot coming soon* |
|Model Registry:|
| *Screenshot coming soon* |
|Promoting a Model to Production:|
| *Screenshot coming soon* |
|Drift Detection Results:|
| *Screenshot coming soon* |

<br>

## Notes

- This project is here to show the life cycle of a model and how to deploy one, so some parts are simpler than they would be in a real production system.
- Everything is in one AWS account to keep it simple. In production, SageMaker (the pipelines, datasets and models) would usually have its own account, and the other accounts would pull what they need from it.
- This project doesn't use GitOps or Argo CD. For a project that does use GitOps, see [project-eks-flux](https://github.com/JunedConnect/project-eks-flux).
- The certificate comes from the Let's Encrypt **staging** server, so your browser will show a warning. For a trusted certificate, switch to the production server in `kubernetes/eks/clusterissuer.yml`.
- Only Grafana has a login. The UI, the model, Prometheus and Alertmanager are open to anyone with the address.
- The performance check needs to know which payments really were fraud. This dataset already has the answers, so it can be checked straight away. A real bank would only find out weeks later, once customers report it.
- Live payments aren't saved back to the Feature Store, so a card's history only updates when a new file is uploaded.

<br>

## Future Improvements

- **Multiple environments** - Everything runs in one environment for now. Having separate ones (e.g. dev and prod) would mean that a new model or change is tested on its own cluster before it reaches the live one.
- **Canary deployments** - Send a small share of payments to a new model first, before moving everything over to it.
- **Scheduled drift checks** - Run the drift detection pipeline automatically, and send an alert when it finds something.
- **Automatic retraining** - Start the training pipeline when drift is found, but still ask for approval before the new model goes live.
- **Explain each result** - The UI only says whether a payment is fraud. It could also show the reason, e.g. "this amount is 12 times what this card normally spends".
- **Live updates to the Feature Store** - Save each payment as it happens, so that a card's history is always up to date.
- **Block unsafe images** - The Trivy scan only reports what it finds. It could stop an image from being pushed if there is something critical.
