# Fraud Finder

This project demonstrates an **end-to-end MLOps platform** for detecting credit card fraud, using **Amazon SageMaker** to train the model and **KServe on Amazon EKS** to serve it. It covers the whole life cycle of a model, i.e. preparing the data, training, testing, releasing it, and checking that it still works well once it is live.

<br>

## Key Features

- **SageMaker Pipelines** - Three separate pipelines for data, training and drift detection
- **Feature Store** - Offline store for training and online store for looking up a card during a live payment
- **Model Comparison** - A new model has to beat the current ones on the same test data before it can be released
- **Model Registry** - Every model version is kept, along with its scores and which stage it is in
- **Shadow Deployment** - A new model is tested on a copy of the live payments before it goes live, without its answers being used
- **Model Releases** - A model needs approval before it moves to Production, and can be rolled back to an older version
- **KServe** - Serves the model on Kubernetes with autoscaling. A custom transformer sits in front of it, which looks up the card and works out the features
- **Drift Detection** - Checks for data drift, prediction drift, performance and concept drift
- **Model Monitoring** - Grafana dashboard showing the requests, response times, CPU and memory
- **CI/CD** - GitHub Actions workflows test the code, deploy the pipelines, build the Docker images and release the models

<br>

## Architecture

![AD](images/architecture-diagram.png)

<br>

### The Life Cycle of a Model

![Data Flow](images/data-flow-diagram.png)

<br>

## How It Works

### Data Pipeline

The data is a [public dataset](https://www.kaggle.com/datasets/kartik2112/fraud-detection) of simulated card payments. This pipeline starts by itself. When a CSV is uploaded to `dataset/raw/` in the S3 bucket, S3 triggers a **Lambda** function, which starts the pipeline and tells it which file to use. The pipeline then:

1. Removes duplicates and columns that are not needed (e.g. names and addresses), and stops if anything is wrong with the data (e.g. missing values)
2. Works out 13 features for each payment, such as the distance from home and how the amount compares with what the card normally spends
3. Writes each new payment to the **offline** store, and the latest details of each card to the **online** store

Payments that are already in the Feature Store are skipped, so uploading the same file again will not write anything twice.

<br>

### Training Pipeline

This is started by hand, by running the `run-training-pipeline` workflow in GitHub Actions. The model is a scikit-learn gradient boosting classifier, and the features were already worked out by the data pipeline, so this one only reads them:

1. **Load** - Reads the most recent 3 months of payments, with their features, from the **offline** store
2. **Prepare** - Splits them by time into 70% for training, 20% for validation and 10% for testing, so the model is always tested on payments that happened after the ones it learned from
3. **Train** - The model learns from the training data. The validation data is then used to choose the score above which a payment counts as fraud
4. **Evaluate** - Scores the new model on the test data. The current Development and Production models are scored on the same data to keep it fair
5. **Register** - Saves the model and its scores to the Model Registry, if its PR-AUC is at least 0.8. If it is not better than the current models, it is saved as Rejected

This does not deploy anything to EKS, as that is a separate step.

**PR-AUC is the score that decides which model is better:**

| Score | Meaning | Used for |
|-------|---------|----------|
| **PR-AUC** | How well the model separates fraud from genuine payments overall. 1 is perfect | **Choosing the better model**, and checking if the live model has got worse |
| **Precision** | Of the payments it flagged, how many were fraud | Information only |
| **Recall** | Of the actual fraud, how much was caught | Information only |
| **F1** | The balance between precision and recall | Choosing the score above which a payment counts as fraud |

Precision or recall alone would be misleading. A model that flags every payment catches all of the fraud, but it is no use to anyone.

<br>

### Releasing a New Model

![Model Release](images/model-release-diagram.png)

A new model starts in **Development**, moves to **Staging** while it is being tested, and goes live in **Production**. Only one model can be **Active** in each stage. When a newer model takes its place, the old one becomes **Archived**. A model that was not good enough is marked as **Rejected**.

Two GitHub Actions workflows move the models, and both find the right model by themselves:

- **Staging** - The `promote-model-sagemaker-staging` workflow moves the model to Staging. It then runs the `deploy-model-eks-shadow` workflow, which puts it on EKS as a [shadow](#shadow-deployment)
- **Production** - The `promote-model-sagemaker-prod` workflow checks that the model has run as a shadow, shows its scores and waits for approval. It then runs the `deploy-model-eks-prod` workflow, which puts it on EKS as the live model, and removes the shadow

<br>

### How a Payment is Checked

1. The **Inference UI** sends the payment to **Istio**, which routes it to the live model
2. The **transformer** looks up the card in the online Feature Store and works out the 13 features. If all 13 were sent, it skips this
3. The **model** gives the payment a fraud score
4. The **transformer** decides if it is fraud. Anything above a set score counts as fraud, and that score is chosen during training

The model and the transformer scale up and down automatically, depending on how many requests they are handling.

<br>

### Shadow Deployment

![Shadow Deployment](images/shadow-deployment-diagram.png)

A model can score well on the test data and still get live payments wrong. To find out before it goes live, the Staging model runs on EKS next to the Production model as a **shadow**. It checks the same payments, but its answers are never used:

1. The **Inference UI** sends the payment once, and **Istio** makes the copy. The Production model never waits for the shadow, so a slow or broken shadow does not affect any payment
2. Each model has its own transformer. The shadow uses the same version as Production, so the model is the only thing that is different
3. The UI shows both answers next to each other, and whether the two models agree. Someone uses this and the model's scores to decide if it should go live

The shadow starts and stops by itself as a model is released:

| What happens | The shadow |
|--------------|------------|
| **A model moves to Staging** | Starts running that model, or switches to it if there already was a shadow |
| **The model is rejected** | Is removed |
| **The model moves to Production** | Is removed, as the model is now the live one |
| **Production is rolled back** | Stays as it is |

If the shadow does not start properly, the workflow fails. The model then cannot move to Production until it has run as a shadow.

When there is no shadow, the copy goes nowhere and payments are checked as normal.

Only payments from the UI are copied, so the [test scripts](INSTRUCTIONS.md#testing-the-model) only reach the Production model. The shadow's payments are logged to their own folder in S3, which keeps them out of the drift checks. The Grafana dashboard has a dropdown to switch between the two models.

Istio needs a few rules to get the copy to the shadow, which are explained step by step in [`kubernetes/base/router.md`](kubernetes/base/router.md).

<br>

### Drift Detection Pipeline

This is started by hand, by running the `run-drift-detection-pipeline` workflow in GitHub Actions. It compares the live payments, which KServe logs to S3, with the data that the model was trained and tested on. It has two steps:

1. **Data and prediction drift** - Looks at the payments and the model's answers. It does not need to know which payments were really fraud
2. **Performance and concept drift** - Compares the model's answers with what was really fraud. This runs second because concept drift is worked out from the performance **and** the data drift result from step 1

PSI measures how different two sets of data are, where 0 means they are the same.

| Check | Question | Counts as drift |
|-------|----------|-----------------|
| **Data drift** | Do the payments look different? | PSI above 0.25 for any feature |
| **Prediction drift** | Is the model answering differently? | PSI of the scores above 0.25, or the share of payments flagged doubles or halves |
| **Performance** | Is the model still right? | PR-AUC drops by more than 0.1 |
| **Concept drift** | Has fraud itself changed? | Performance dropped, but there is no data drift |

For example, this is what the checks say when the same week of payments is sent in three different ways:

| What was sent | Data drift | Prediction drift | Performance | Concept drift |
|---------------|------------|------------------|-------------|---------------|
| The payments as they are | No | No | Fine | No |
| Every amount multiplied by 3 | Yes | Yes | Dropped | Cannot tell, as the new amounts could be the only reason |
| The payments as they are, but different ones are marked as fraud | No | No | Dropped | Likely, as the payments are the same and only the fraud is different |

The results are shown on the GitHub Actions run and saved to S3. Nothing happens by itself after this. Someone decides whether to train again or roll back.

<br>

#### Payments Used for Testing

There are no real customers, so a script (`send_payments.py`) sends a week of payments from the dataset to the live model:

- **They are newer than the ones in the Feature Store** - The model has already learned from the older ones, so the results would look better than they really are
- **They are not random** - Random payments would nearly always look like data drift, and there would be no real answer to check the model against
- **All 13 features are sent** - The online store only knows each card as it was at the last upload. Over a week of payments this gets more and more out of date, which would look like drift

<br>

## Directory Structure

```
./
├── .github/
│   └── workflows/                 # GitHub Actions workflows
├── dataset/                       # The CSV files go here (they are not stored in Git)
│   └── split/                     # One file for each quarter of the year
├── docker-images/
│   ├── inference-ui/              # Web page for sending payments to the model
│   ├── sklearn-server/            # KServe's model server with scikit-learn 1.9
│   └── transformer/               # Looks up the card's spending history
├── images/                        # Diagrams (open the PNGs in draw.io to edit them)
├── kubernetes/
│   ├── base/                      # What both clusters share (model, UI, monitoring dashboard)
│   ├── base-shadow/               # The shadow, which runs the Staging model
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
├── terraform/
│   ├── lambda/                    # Function that starts the data pipeline
│   ├── modules/                   # Terraform modules
│   └── [terraform files]          # Root Terraform (.tf) files
└── tests/                         # Automated tests, which the workflows run
    ├── pipelines/                 # For the code in the three pipelines
    └── transformer/               # For the transformer
```

There is more detail on the Kubernetes side in [`kubernetes/README.md`](kubernetes/README.md), and on the tests in [`tests/README.md`](tests/README.md).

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

- Everything is in one AWS account to keep it simple. Usually the data, SageMaker and its Model Registry would be in one account. The cluster would be in a different one, and pull the model from the first.
- This project does not use GitOps. For one that does, see [project-eks-flux](https://github.com/JunedConnect/project-eks-flux).
- The dataset already says which payments were fraud, so performance can be checked straight away. A real bank would only find out weeks later.

<br>

## Future Improvements

- **Multiple environments** - Test changes on a separate cluster first
- **Scheduled drift checks** - Run them automatically and send an alert
- **Automatic retraining** - Train again when drift is found
- **Explain each result** - Show why a payment was marked as fraud
- **Live updates to the Feature Store** - Save each payment as it happens
