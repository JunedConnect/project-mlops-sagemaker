# Instructions

How to set up, use and remove the project. For what it is and how it works, see the [README](README.md).

- [Prerequisites](#prerequisites)
- [Configuration](#configuration)
- [Deployment Steps](#deployment-steps)
- [Updating Later On](#updating-later-on)
- [Running it Locally](#running-it-locally)
- [Accessing the Platform](#accessing-the-platform)
- [How to Use the App](#how-to-use-the-app)
- [Testing the Model](#testing-the-model)
- [Where to Check Things](#where-to-check-things)
- [Cleanup](#cleanup)

<br>

## Prerequisites

- Terraform (>= 1.11.0)
- AWS CLI, logged in as an IAM user that can create resources
- kubectl
- Helm
- uv
- jq
- Docker and kind (only for running it locally)
- Your own copy (fork) of this repository, as the GitHub Actions workflows run from it
- A domain which you can add DNS records to
- An S3 bucket for the Terraform state

<br>

### GitHub Actions IAM Role (manual, one-time)

The workflows log in to AWS using OIDC, so no AWS keys are stored in GitHub. Create this role manually in AWS:

1. In IAM, add GitHub as an OIDC identity provider. The URL is `https://token.actions.githubusercontent.com` and the audience is `sts.amazonaws.com`
2. Create an IAM role called `github-cicd-role` that trusts this provider, but only for your repository (e.g. `repo:your-username/your-repo:*`)
3. Give the role access to these:

| Service | What the workflows use it for |
|---------|-------------------------------|
| **SageMaker** | Deploying and running the pipelines, and moving models between stages |
| **S3** | Reading and writing files in the project's bucket |
| **ECR** | Pushing the Docker images |
| **EKS** | Connecting to the cluster (`eks:DescribeCluster`) |
| **IAM** | Letting the pipelines use the SageMaker role (`iam:PassRole` on `mlops-sagemaker-dev-sagemaker-role`) |

<br>

### Dataset

The data is not stored in this repository. It is the [Credit Card Transactions Fraud Detection Dataset](https://www.kaggle.com/datasets/kartik2112/fraud-detection) from Kaggle, which has around 1.85 million simulated payments from 2019 and 2020.

Download it, put `fraudTrain.csv` and `fraudTest.csv` in a folder called `dataset`, and create an empty folder inside it called `split`. Then join the two files and split them into quarters:

```bash
cd model
uv run python - <<'PY'
import pandas as pd

files = ["../dataset/fraudTrain.csv", "../dataset/fraudTest.csv"]
df = pd.concat(pd.read_csv(file, index_col=0, dtype=str) for file in files)
quarters = pd.to_datetime(df["trans_date_trans_time"]).dt.to_period("Q")
for quarter, payments in df.groupby(quarters):
    payments.to_csv(f"../dataset/split/fraud_dataset_{quarter.year}_q{quarter.quarter}.csv", index=False)
PY
```

This creates 8 files, from `fraud_dataset_2019_q1.csv` to `fraud_dataset_2020_q4.csv`.

<br>

## Configuration

The files contain the values used for this project, so replace them with your own before deploying.

<br>

### 1. Search and Replace

Search the whole project for each of these and replace it everywhere:

| Search for | Replace with | How to find yours |
|------------|--------------|-------------------|
| `677276074604` | Your AWS account ID, which is a 12-digit number | `aws sts get-caller-identity --query Account --output text` |
| `lab.juned.co.uk` | The domain you want to use, e.g. `lab.example.com` | This has to be a domain you own, or a subdomain of it |

This also updates the role names, the bucket name, the ECR addresses and the model's address (`MODEL_URL`) in the test scripts, as they all contain one of these two values.

<br>

### 2. Set the Rest

| File | Setting | What to put |
|------|---------|-------------|
| `terraform/terraform.tfvars` | `admin_user_arn` | The IAM user you use on your computer. It gets admin access to the cluster, so you can run `kubectl` and the `make` commands. You can find it with `aws sts get-caller-identity --query Arn --output text` |
| `terraform/terraform.tfvars` | `studio_user_profile_name` | Any name for your SageMaker Studio profile |
| `terraform/provider.tf` | `bucket` | The name of your S3 bucket for the Terraform state |
| `kubernetes/eks/clusterissuer.yml` | `email` | Your email address, which Let's Encrypt uses to contact you about your certificates |

If you gave the GitHub role a different name, change `github-cicd-role` in the workflows and in `terraform.tfvars` too.

<br>

### 3. Names and Region (optional)

Everything is called `mlops-sagemaker-dev`, which comes from `Project` and `Environment` under `aws_tags` in `terraform.tfvars`. **It is easiest to leave these two as they are.** If you do change them, only Terraform picks up the new name, so you also have to search for `mlops-sagemaker-dev` and replace it in the rest of the project.

Everything runs in the `eu-west-2` (London) region.

<br>

### 4. Commit and Push

Push your changes to the `dev` branch. The workflows use the files on GitHub, not the ones on your computer.

<br>

## Deployment Steps

**Important**: Follow this order, as each step needs the one before it.

1. **Deploy the Infrastructure**
   ```bash
   cd terraform && terraform init && terraform apply
   ```
   This creates the VPC, EKS cluster, S3 bucket, ECR repositories, Lambda, Route53 hosted zone and everything in SageMaker. The cluster and the pipelines are empty at this point.

   **Note**: The cluster costs money for as long as it is running, even if you are not using it. See [Cleanup](#cleanup) for how to remove it.

<br>

2. **Point Your Domain to Route53**

   Terraform created a hosted zone for your domain, but nothing uses it until you add its nameservers to your main domain. For example, if you are using `lab.example.com`:
   - In the AWS Console, go to Route53 → Hosted zones → `lab.example.com`, and copy the four nameservers from the `NS` record
   - Go to where the DNS for `example.com` is managed, and add an `NS` record called `lab` with those four nameservers
     - If this is Cloudflare or another provider, add it on their DNS page (in Cloudflare, add one record for each nameserver)
     - If this is Route53, add it in the hosted zone for `example.com`
   - Check that it worked, which should show the same four nameservers:
     ```bash
     dig +short NS lab.example.com
     ```

   If you destroy everything and deploy it again, AWS gives you new nameservers, so this has to be done again.

<br>

3. **Deploy the Pipelines**
   - Go to GitHub Actions and run each of these:
     - `deploy-data-pipeline`
     - `deploy-training-pipeline`
     - `deploy-drift-detection-pipeline`
   - This only uploads the pipelines to SageMaker, it does not run them
   - After this, they deploy automatically whenever their code changes on the `dev` branch

<br>

4. **Upload the Data**
   ```bash
   aws s3 cp dataset/split/fraud_dataset_2019_q1.csv s3://mlops-sagemaker-dev-<account-id>/dataset/raw/
   ```
   This starts the data pipeline, which you can follow in SageMaker Studio.

   To add more quarters, upload the files in date order. Once a run finishes, wait around 15 minutes before uploading the next one, as this is how long the offline store takes to update.

<br>

5. **Train the Model**
   - Wait around 15 minutes after the last data pipeline run
   - Go to GitHub Actions → `run-training-pipeline` → Run workflow
   - The result is shown in the summary of the run

   This saves the model in the Model Registry as **Development**. It does not deploy it to EKS, as this happens in the next steps.

<br>

6. **Build and Push the Docker Images**
   - Go to GitHub Actions → `docker-build-push-deploy-eks` → Run workflow
     - Run it once for each image, i.e. `inference-ui`, `fraud-transformer` and `sklearnserver-1-9`
     - Leave "Deploy to EKS" off, as there is nothing on the cluster to update yet
   - The images are tagged with the ID (SHA) of the commit they were built from. Put this in:
     - `kubernetes/eks/kustomization.yml` - `newTag` for `inference-ui` and `fraud-transformer`
     - `kubernetes/eks/helm-values/kserve-values.yml` - `tag` for `sklearnserver-1-9`

<br>

7. **Set up the Cluster**
   ```bash
   cd kubernetes
   make eks
   ```
   This installs Cert-Manager, Istio, Knative, External-DNS, KServe, Prometheus and Grafana.

<br>

8. **Deploy the Model and the UI**
   ```bash
   make deploy-eks MODEL_STAGE=Development
   ```
   This finds the Development model, and deploys it along with the transformer, the UI and the dashboard. It uses Development because there is no Production model yet.

   It also writes the model's details into `kubernetes/eks/kustomization.yml`, so commit and push this before the next step.

<br>

9. **Move the Model to Production**
   - In your GitHub repository, go to Settings → Environments, create one called `production` and add yourself as a required reviewer. Without this, the model goes to Production without waiting for approval
   - Go to GitHub Actions → `promote-model-sagemaker-staging` → Run workflow, with `promote` selected
   - Do the same with `promote-model-sagemaker-prod`. It shows which model it found and its scores, so check these and approve it
   - Once approved, it runs `deploy-model-eks` for you, which puts the Production model on the cluster

<br>

## Updating Later On

- **New model** - Run `run-training-pipeline`, then `promote-model-sagemaker-staging`, then `promote-model-sagemaker-prod`
- **Go back to the previous model** - Run `promote-model-sagemaker-prod` with `rollback` selected
- **New image** - Run `docker-build-push-deploy-eks` with "Deploy to EKS" on
- **Anything else in `kubernetes/eks/`** - Run `make deploy-eks`

`deploy-model-eks` can also be run by itself. There is only one cluster, so choosing Development replaces the model that is running.

`deploy-model-eks` and `docker-build-push-deploy-eks` commit the change for you, so run `git pull` before using `make deploy-eks`.

<br>

## Running it Locally

You can run the same model on a kind cluster on your computer instead of EKS. The model and the Feature Store are still in AWS, so you need steps 1 and 3 to 5 from [Deployment Steps](#deployment-steps) first. Terraform also creates the EKS cluster, even though kind does not use it.

1. In the AWS Console, create an access key for the `mlops-sagemaker-dev-kind` IAM user. Terraform creates this user with only the access that kind needs

2. Create a file called `kubernetes/.env` and add the key to it (this file is ignored by Git):
   ```bash
   AWS_ACCESS_KEY_ID=your-access-key
   AWS_SECRET_ACCESS_KEY=your-secret-key
   AWS_DEFAULT_REGION=eu-west-2
   ```

3. Create the cluster and deploy everything. This also builds the Docker images on your computer:
   ```bash
   cd kubernetes
   make kind MODEL_STAGE=Development
   ```

If you already have a model in Production and want to use that one, run `make kind` by itself.

<br>

## Accessing the Platform

| Service | EKS | kind |
|---------|-----|------|
| **Inference UI** | `https://fraud.<your-domain>` | http://localhost:8080 |
| **Grafana** | `https://grafana.<your-domain>` | http://localhost:3000 |
| **Prometheus** | `https://prometheus.<your-domain>` | http://localhost:9090 |
| **Alertmanager** | `https://alertmanager.<your-domain>` | http://localhost:9093 |

On kind, these work as soon as `make kind` finishes.

On EKS, your browser will show a warning, as the certificate comes from the Let's Encrypt **staging** server. For a trusted certificate, switch to the production server in `kubernetes/eks/clusterissuer.yml`.

Only Grafana has a login. The UI, the model, Prometheus and Alertmanager are open to anyone with the address.

For Grafana, the username is `admin` and you can get the password with:
```bash
kubectl get secret -n monitor prom-graf-grafana -o jsonpath='{.data.admin-password}' | base64 -d
```

The dashboard is called **Fraud model**. It shows the number of requests, how long each part takes, and the pods, CPU and memory being used.

<br>

## How to Use the App

### Web Interface

The UI has two ways of checking a payment:
- **All features** - Fill in everything yourself, including the card's history
- **Look up card** - Only fill in the payment and the card number, and the rest comes from the Feature Store

<br>

### API

You can also send a payment straight to the model, without using the UI. The address depends on where it is running:

| Cluster | Address | Before you start |
|---------|---------|------------------|
| **EKS** | `http://fraud.<your-domain>` | Nothing to run |
| **kind** | `http://localhost:8081` | Run the port-forward below |

On kind, only the UI and the monitoring tools have a localhost address by default. To reach the model, run this in a separate terminal and leave it running:

```bash
kubectl port-forward -n istio-system svc/istio-ingressgateway 8081:80
```

Then send the payment, replacing `<address>` with the one from the table:

```bash
curl "<address>/v1/models/fraud-model:predict" \
  -H "Host: fraud-model.model.example.com" \
  -H "Content-Type: application/json" \
  -d '{
    "instances": [{
      "cc_num": 60416207185,
      "category": "shopping_net",
      "amt": 950.00,
      "trans_time": "2020-06-20T02:14",
      "merch_lat": 40.7,
      "merch_long": -74.0
    }]
  }'
```

The `Host` line stays the same on both clusters. It tells Istio to send the payment to the model.

It returns `fraud` (true or false), `probability` (the fraud score) and `threshold` (a score above this counts as fraud).

The date has to be later than the card's last payment in the Feature Store, otherwise it gets rejected. If you have uploaded data past June 2020, use a later date than the one above.

<br>

## Testing the Model

There are two scripts for testing the live model, and both of them send it payments from the dataset:

| Script | What it is for |
|--------|----------------|
| `send_payments.py` | **Drift detection** - Sends a week of payments, so there is something to check for drift |
| `locustfile.py` | **Load test** - Sends a lot of payments at once, to see how the model copes |

They use the EKS cluster by default. To use kind instead, change `MODEL_URL` at the top of the script to `http://localhost:8081/v1/models/fraud-model:predict`, and keep the port-forward from the [API](#api) section running.

<br>

### Which Files to Use

Both scripts need a file from `dataset/split/` with payments that are **newer** than the ones you uploaded in step 4:
- **Drift detection** - The model has already learned from the older payments, so the results would look better than they really are
- **Load test** - The payments would be rejected, as they are older than what the Feature Store already has for each card

You choose the files with these two options:

| Option | What it is | Used by |
|--------|------------|---------|
| `--input` | The quarter to send payments from | Both |
| `--history` | The quarter before `--input`. It is only used to work out what each card did in the 30 days before, and none of its payments are sent | Drift detection only |

For example:

| Last quarter you uploaded | `--input` | `--history` |
|---------------------------|-----------|-------------|
| 2019 Q1 | 2019 Q2 | 2019 Q1 |
| **2019 Q2** (used in the examples below) | **2019 Q3** | **2019 Q2** |
| 2019 Q3 | 2019 Q4 | 2019 Q3 |

Do not upload the `--input` quarter to `dataset/raw/` until you have finished testing with it.

<br>

### Drift Detection

1. Send a week of payments to the model:
   ```bash
   cd model
   uv run python src/drift_detection/send_payments.py \
     --input ../dataset/split/fraud_dataset_2019_q3.csv \
     --history ../dataset/split/fraud_dataset_2019_q2.csv \
     --start 2019-07-01 --batch-name 2019_q3_week1
   ```
   - `--start` is the first day to send, and has to be inside the `--input` quarter
   - `--batch-name` is any new name for this week of payments. The results are saved under it

2. Go to GitHub Actions → `run-drift-detection-pipeline` → Run workflow
   - Leave the batch name empty to check the newest one
   - The results are shown in the summary of the run

<br>

### Load Test

1. Start Locust, which picks random payments from the `--input` quarter:
   ```bash
   cd model
   uv run --with locust==2.48.0 locust -f src/load_test/locustfile.py --web-host localhost \
     --input ../dataset/split/fraud_dataset_2019_q3.csv
   ```

2. Open http://localhost:8089 and choose the number of users. Each user sends one payment a second

3. Open the **Fraud model** dashboard in Grafana to see how the model is coping

Do not run this at the same time as `send_payments.py`, as the payments would get mixed together in the drift results.

<br>

## Where to Check Things

If something does not look right, these are the places to look:

| What | Where |
|------|-------|
| **Did the upload start the data pipeline?** | CloudWatch → log group `/aws/lambda/mlops-sagemaker-dev-start-data-pipeline` |
| **Did a pipeline run work?** | SageMaker Studio → Pipelines → choose the pipeline → Executions |
| **Why did a step fail?** | Click on the step in Studio → Logs. Or CloudWatch → log group `/aws/sagemaker/ProcessingJobs` (`/aws/sagemaker/TrainingJobs` for the Train step) |
| **The jobs behind each step** | AWS Console → SageMaker AI → Processing jobs, or Training jobs for the Train step |
| **Data in the offline store** | `feature-store/` in the S3 bucket |

To see what the online store has for a card:

```bash
aws sagemaker-featurestore-runtime get-record \
  --feature-group-name mlops-sagemaker-dev-cards \
  --record-identifier-value-as-string 60416207185
```

<br>

## Cleanup

Follow this order, otherwise some things get left behind and keep costing money.

1. **Remove the Cluster**

   For EKS, this also removes the load balancer and the DNS records, which Terraform does not know about:
   ```bash
   cd kubernetes && make destroy-eks
   ```

   For kind:
   ```bash
   cd kubernetes && make delete-kind
   ```
   This only removes the cluster on your computer. **Everything in AWS is still running**, so carry on with the next steps if you want to remove that too.

<br>

2. **Delete These by Hand**

   Terraform cannot delete these while they still have something in them:
   - Everything inside the S3 bucket, including old versions of the files (the **Empty** button in the AWS Console does both)
   - All of the images in the three ECR repositories
   - The access key for the `mlops-sagemaker-dev-kind` IAM user, if you made one
   - Every model version in the Model Registry:
     ```bash
     for MODEL in $(aws sagemaker list-model-packages --model-package-group-name mlops-sagemaker-dev \
       --query 'ModelPackageSummaryList[].ModelPackageArn' --output text); do
       aws sagemaker delete-model-package --model-package-name $MODEL
     done
     ```

<br>

3. **Destroy the Infrastructure**
   ```bash
   cd terraform && terraform destroy
   ```
   If this gets stuck on the VPC, delete the EFS file system and the two security groups called `security-group-for-inbound-nfs-...` and `security-group-for-outbound-nfs-...`, then run it again. SageMaker Studio creates these itself, so Terraform does not know about them.

<br>

4. **Remove What You Created Yourself**

   Terraform did not create these, so delete them if you no longer need them:
   - The `NS` record on your main domain
   - The `github-cicd-role` IAM role and the GitHub OIDC provider
   - The S3 bucket for the Terraform state
