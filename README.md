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

1. Removes duplicates and columns that are not needed (e.g. names and addresses), and stops if anything is wrong with the data (e.g. missing values)
2. Works out 13 features for each payment, such as the distance from home and how the amount compares with what the card normally spends
3. Writes each new payment to the **offline** store, and the latest details of each card to the **online** store

Payments that are already in the Feature Store are skipped, so uploading the same file again will not write anything twice.

<br>

### Training Pipeline

The model is a scikit-learn gradient boosting classifier. The features were already worked out by the data pipeline, so this one only reads them. The pipeline then:

1. **Load** - Reads the most recent 3 months of payments, with their features, from the **offline** store
2. **Prepare** - Splits them by time into 70% for training, 20% for validation and 10% for testing, so the model is always tested on payments that happened after the ones it learned from
3. **Train** - The model learns from the training data. The validation data is then used to choose the score above which a payment counts as fraud
4. **Evaluate** - Scores the new model on the test data. The current Development and Production models are scored on the same data to keep it fair
5. **Register** - Saves the model and its scores to the Model Registry, if its PR-AUC is at least 0.8. If it is not better than the current models, it is saved as Rejected

This does not deploy anything to EKS. The model only goes there when it is released.

**PR-AUC is the score that decides which model is better.** The others are there to help explain the result:

| Score | Meaning | Used for |
|-------|---------|----------|
| **PR-AUC** | How well the model separates fraud from genuine payments overall. 1 is perfect | **Choosing the better model**, and checking if the live model has got worse |
| **Precision** | Of the payments it flagged, how many were fraud | Information only |
| **Recall** | Of the actual fraud, how much was caught | Information only |
| **F1** | The balance between precision and recall | Choosing the score above which a payment counts as fraud |

Precision or recall alone would be misleading. A model that flags every payment catches all of the fraud, but it is no use to anyone.

<br>

### Releasing a New Model

![Model Release](https://raw.githubusercontent.com/JunedConnect/project-mlops-sagemaker/dev/images/model-release-diagram.png)

| Workflow | Option | What it does |
|----------|--------|--------------|
| **`promote-model-sagemaker-staging`** | `promote` | Moves the Development model to Staging |
| | `reject` | Marks the Staging model as Rejected |
| **`promote-model-sagemaker-prod`** | `promote` | Moves the Staging model to Production, and archives the previous one |
| | `rollback` | Brings back the most recently archived Production model, and marks the current one as Rejected |

These workflows find the right version by themselves. The prod one shows the version and its scores, waits for approval, and then runs `deploy-model-eks` to put it on EKS. Staging does not run the model yet, so for now someone decides by looking at its scores.

Each stage has one model in use at a time, and every model has one of these statuses:

| Status | Meaning |
|--------|---------|
| **Active** | The model currently in that stage |
| **Archived** | It was replaced by a newer model. This happens in all three stages |
| **Rejected** | It was not better than the current models, was rejected in Staging, or was rolled back in Production |

<br>

### Drift Detection Pipeline

This compares the live payments, which KServe logs to S3, with the data that the model was trained and tested on. It has two steps:

1. **Data and prediction drift** - Looks at the payments and the model's answers. It does not need to know which payments were really fraud
2. **Performance and concept drift** - Compares the model's answers with what was really fraud. This runs second because concept drift is worked out from the performance **and** the data drift result from step 1

| Check | Question | Counts as drift |
|-------|----------|-----------------|
| **Data drift** | Do the payments look different? | PSI above 0.25 for any feature |
| **Prediction drift** | Is the model answering differently? | PSI of the scores above 0.25, or the share of payments flagged doubles or halves |
| **Performance** | Is the model still right? | PR-AUC drops by more than 0.1 |
| **Concept drift** | Has fraud itself changed? | Performance dropped, but there is no data drift |

PSI measures how different two sets of data are, where 0 means they are the same.

For example, this is what the checks say when the same week of payments is sent in three different ways:

| What was sent | Data drift | Prediction drift | Performance | Concept drift |
|---------------|------------|------------------|-------------|---------------|
| The payments as they are | No | No | Fine | No |
| Every amount multiplied by 3 | Yes | Yes | Dropped | Cannot tell |
| The payments as they are, but different ones are marked as fraud | No | No | Dropped | Likely |

- **Second row** - The amounts changed, which could be the only reason that performance dropped. This means it cannot tell if fraud has changed as well.
- **Third row** - The payments are exactly the same, so there is no data drift. Only the answer to "which ones were fraud?" is different, and this is what concept drift means.

Nothing happens by itself after this. Someone looks at the results, and decides whether to train again or roll back.

<br>

#### Payments Used for Testing

There are no real customers, so a script (`send_payments.py`) sends a week of payments from the dataset to the live model.

- **Why they have to be newer than the ones in the Feature Store** - The model has already learned from the older ones. Testing it on those would be like giving someone an exam they have already seen the answers to, so the results would look better than they really are.
- **Why they are not made up** - Random payments would not look like normal spending, so it would nearly always find data drift. There would also be no real answer to check the model against.
- **Why the script sends all 13 features** - Normally only the payment is sent, and the card is looked up in the online store. That store only knows each card as it was at the last upload, and sending payments does not update it. Over a week of payments, the card's history would become more and more out of date, which would look like drift. The script works out the features itself instead, using the same code as the data pipeline.

<br>

## How a Payment is Checked

1. The **Inference UI** sends the payment to the model's address inside the cluster
2. The **transformer** looks up the card in the online Feature Store and works out the 13 features
3. The **model** gives the payment a fraud score
4. The **transformer** decides if it is fraud. Anything above a set score counts as fraud, and that score is chosen during training

The model and the transformer scale up and down automatically, depending on how many requests they are handling.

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
│   ├── eks/                       # Only what is different on EKS
│   ├── kind/                      # Only what is different on kind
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
- This project does not use GitOps. For one that does, see [project-eks-flux](https://github.com/JunedConnect/project-eks-flux).
- The dataset already says which payments were fraud, so performance can be checked straight away. A real bank would only find out weeks later.

<br>

## Future Improvements

- **Multiple environments** - Test changes on a separate cluster first
- **Scheduled drift checks** - Run them automatically and send an alert
- **Automatic retraining** - Train again when drift is found
- **Explain each result** - Show why a payment was marked as fraud
- **Live updates to the Feature Store** - Save each payment as it happens
