# Fraud Finder

This project demonstrates an **end-to-end MLOps platform** for detecting credit card fraud, using **Amazon SageMaker** to train the model and **KServe on Amazon EKS** to serve it. It covers the whole life cycle of a model, i.e. preparing the data, training, testing, releasing it, and checking that it still works well once it is live.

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

This starts by itself. When a CSV is uploaded to `dataset/raw/` in the S3 bucket, S3 triggers a **Lambda** function, which starts the pipeline and tells it which file to use. The pipeline then:

1. Removes duplicates and columns that aren't needed (e.g. names and addresses), and stops if anything is wrong with the data (e.g. missing values)
2. Works out 13 features for each payment, such as the distance from home and how the amount compares with what the card normally spends
3. Writes each new payment to the **offline** store, and the latest details of each card to the **online** store

Payments that are already in the Feature Store are skipped, so uploading the same file again won't write anything twice.

<br>

### Training Pipeline

The model is a scikit-learn gradient boosting classifier, trained on the most recent 3 months of payments. The data is split by time (70% train, 20% validation, 10% test), so it's always tested on payments that happened after the ones it learned from.

Every model gets these scores. PR-AUC decides which model is better, and the current models are scored again on the same test data to keep it fair:

| Score | Meaning |
|-------|---------|
| **PR-AUC** | Overall score, which suits rare events like fraud |
| **Precision** | Of the payments it flagged, how many were fraud |
| **Recall** | Of the actual fraud, how much was caught |

<br>

### Releasing a New Model

![Model Release](https://raw.githubusercontent.com/JunedConnect/project-mlops-sagemaker/dev/images/model-release-diagram.png)

| Workflow | Option | What it does |
|----------|--------|--------------|
| **`promote-model-sagemaker-staging`** | `promote` | Moves the Development model to Staging |
| | `reject` | Marks the Staging model as Rejected |
| **`promote-model-sagemaker-prod`** | `promote` | Moves the Staging model to Production, and archives the previous one |
| | `rollback` | Brings back the most recently archived Production model, and marks the current one as Rejected |

These workflows find the right version by themselves. The prod one shows the version and its scores, waits for approval, and then runs `deploy-model-eks` to put it on EKS. Staging doesn't run the model yet, so for now someone decides by looking at its scores.

<br>

### Drift Detection Pipeline

This compares the live payments, which KServe logs to S3, with the data that the model was trained and tested on.

| Check | Question | Counts as drift |
|-------|----------|-----------------|
| **Data drift** | Do the payments look different? | PSI above 0.25 for any feature |
| **Prediction drift** | Is the model answering differently? | PSI of the scores above 0.25, or the share of payments flagged doubles or halves |
| **Performance** | Is the model still right? | PR-AUC drops by more than 0.1 |
| **Concept drift** | Has fraud itself changed? | Performance dropped, but there is no data drift |

PSI measures how different two sets of data are, where 0 means they are the same.

For example, this is what the checks would say if the same payments were changed in different ways:

| Payments | Data drift | Prediction drift | Performance | Concept drift |
|----------|------------|------------------|-------------|---------------|
| Not changed | No | No | Fine | No |
| Every amount multiplied by 3 | Yes | Yes | Dropped | Can't tell, as the data changed too |
| Fraud moved to small payments | No | No | Dropped | Likely |

Nothing happens by itself after this. Someone looks at the results, and decides whether to train again or roll back.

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

To set it up and use it yourself, follow [`INSTRUCTIONS.md`](INSTRUCTIONS.md).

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

- Everything is in one AWS account to keep it simple. In production, SageMaker would usually have its own account, and the others would pull what they need from it.
- This project doesn't use GitOps. For one that does, see [project-eks-flux](https://github.com/JunedConnect/project-eks-flux).
- The dataset already says which payments were fraud, so performance can be checked straight away. A real bank would only find out weeks later.

<br>

## Future Improvements

- **Multiple environments** - Test changes on a separate cluster first
- **Scheduled drift checks** - Run them automatically and send an alert
- **Automatic retraining** - Train again when drift is found
- **Explain each result** - Show why a payment was marked as fraud
- **Live updates to the Feature Store** - Save each payment as it happens
