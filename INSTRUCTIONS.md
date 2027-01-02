# Instructions

How to set up, use and remove the project. For what it is and how it works, see the [README](README.md).

The commands are for Linux, or WSL on Windows. Each block starts from the main folder of the project.

A **workflow** is run from the Actions tab on GitHub, a **pipeline** runs in SageMaker, and anything starting with `make` is run on your computer. On GitHub, the workflow names start with a number to show the order, e.g. `1A-deploy-data-pipeline`.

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

- An AWS account. If you are making a new one, choose **Sign up for AWS (advanced)**, as the normal sign-up picks the region for you
- Terraform (>= 1.11.0)
- AWS CLI, logged in as an IAM user with admin access, and set to London with `aws configure set region eu-west-2`
- kubectl
- Helm
- uv
- jq and make
- Docker and kind (only for running it locally)
- Your own copy (fork) of this repository, as the GitHub Actions workflows run from it
- A domain which you can add DNS records to
- An S3 bucket in `eu-west-2` for the Terraform state

If your AWS account is new, some of its limits are too low for this project. In the AWS Console, go to Service Quotas and ask for these first:

| Service | Limit | Needed |
|---------|-------|--------|
| **Amazon SageMaker** | `ml.m5.xlarge for processing job usage` | 1 |
| **Amazon SageMaker** | `ml.m5.xlarge for training job usage` | 1 |
| **Amazon EC2** | `All Standard (A, C, D, H, I, M, R, T, Z) Spot Instance Requests` | 6 |

<br>

### GitHub Actions IAM Role (manual, one-time)

The workflows log in to AWS using OIDC, so no AWS keys are stored in GitHub. Create this role manually in AWS:

1. In IAM, add GitHub as an OIDC identity provider. The URL is `https://token.actions.githubusercontent.com` and the audience is `sts.amazonaws.com`
2. Create an IAM role called `github-cicd-role` that trusts this provider, using your GitHub username and the name of your repository
3. GitHub adds ID numbers to the name of a newer repository when it logs in to AWS, which the form in the AWS Console does not accept. Run this to see the full name:
   ```bash
   curl -s https://api.github.com/repos/<your-username>/<your-repo> | jq -r '"repo:\(.owner.login)@\(.owner.id)/\(.name)@\(.id):*"'
   ```
   Then edit the role's trust policy, and put it as the value of `token.actions.githubusercontent.com:sub`, under `StringLike`
4. Give the role access to these:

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

The download has two files, `fraudTrain.csv` and `fraudTest.csv`. Put both of them in the `dataset` folder.

The project uses one file for each quarter of the year instead, so you can add the data a bit at a time and keep the newer payments for testing. The commands below:

1. **Join** the two files, which gives one list of payments from January 2019 to December 2020
2. **Split** that list by date into quarters, i.e. Q1 is January to March, Q2 is April to June, Q3 is July to September and Q4 is October to December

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

This creates 8 files in `dataset/split/`, from `fraud_dataset_2019_q1.csv` to `fraud_dataset_2020_q4.csv`.

<br>

## Configuration

The files contain the values used for this project, so replace them with your own before deploying.

<br>

### 1. Search and Replace

Search the whole project for each of these and replace it everywhere:

| Search for | Replace with | How to find yours |
|------------|--------------|-------------------|
| `677276074604` | Your AWS account ID, which is a 12-digit number | `aws sts get-caller-identity --query Account --output text` |
| `lab.juned.co.uk` | The address you want to use, e.g. `lab.example.com` | This has to be a subdomain of a domain you own |

This also updates the role names, the bucket name, the ECR addresses and the model's address (`MODEL_URL`) in the test scripts, as they all contain one of these two values.

<br>

### 2. Set the Rest

| File | Setting | What to put |
|------|---------|-------------|
| `terraform/terraform.tfvars` | `admin_user_arn` | The IAM user you use on your computer. It gets admin access to the cluster, so you can run `kubectl` and the `make` commands. You can find it with `aws sts get-caller-identity --query Arn --output text` |
| `terraform/terraform.tfvars` | `Owner` and `studio_user_profile_name` | Your name, without spaces. `Owner` is added as a tag to everything Terraform creates, and the other one is your SageMaker Studio profile |
| `terraform/provider.tf` | `bucket` | The name of your S3 bucket for the Terraform state |
| `kubernetes/eks/clusterissuer.yml` | `email` | Your email address, which Let's Encrypt uses to contact you about your certificates |

Everything is called `mlops-sagemaker-dev` and runs in `eu-west-2` (London). **It is easiest to leave both as they are.** If you change `Project` or `Environment` in `terraform.tfvars`, only Terraform picks up the new name, so you also have to search for `mlops-sagemaker-dev` and replace it in the rest of the project.

<br>

### 3. Commit and Push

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
   - Open the Actions tab of your repository and enable the workflows, as GitHub turns them off in a fork
   - Run each of these workflows. To run one, choose it on the left and click **Run workflow**:
     - `deploy-data-pipeline`
     - `deploy-training-pipeline`
     - `deploy-drift-detection-pipeline`
   - This only uploads the pipelines to SageMaker, it does not run them
   - After this, these workflows run by themselves whenever the code of their pipeline changes on the `dev` branch

<br>

4. **Upload the Data**
   ```bash
   aws s3 cp dataset/split/fraud_dataset_2019_q1.csv s3://mlops-sagemaker-dev-<account-id>/dataset/raw/
   ```
   This starts the data pipeline, which you can follow in SageMaker Studio (see [Where to Check Things](#where-to-check-things)).

   To add more quarters, upload them one by one in date order, and do not skip any. Some features look at what a card did in the last 30 days, so these would be wrong if a quarter is missing, and nothing would warn you. Once a run finishes, wait around 15 minutes before uploading the next one, as this is how long the offline store takes to update.

<br>

5. **Train the Model**
   - Wait around 15 minutes after the last data pipeline run
   - Run the `run-training-pipeline` workflow
   - The result is shown in the summary of the run

   This saves the model in the Model Registry as **Development**.

<br>

6. **Build and Push the Docker Images**
   - Run the `docker-build-push-deploy-eks` workflow once for each image, i.e. `inference-ui`, `fraud-transformer` and `sklearnserver-1-9`
   - Leave "Deploy to EKS" off, as there is nothing on the cluster to update yet
   - The images are tagged with the ID (SHA) of the commit they were built from, which you can see with `git rev-parse HEAD`. Put this in:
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
   cd kubernetes
   make deploy-eks MODEL_STAGE=Development
   ```
   This finds the Development model, and deploys it along with the transformer, the UI and the dashboard.

   `MODEL_STAGE=Development` is only needed until you have a model in Production, which is the next step. After that, you can run `make deploy-eks` by itself, as it uses Production by default.

   The command also writes the model's details into `kubernetes/eks/kustomization.yml`. Commit and push this, along with the image tags from step 6, before the next step.

<br>

9. **Move the Model to Production**
   - In your GitHub repository, go to Settings → Environments, create one called `production` and add yourself as a required reviewer. Without this, the model goes to Production without waiting for approval
   - Run the `promote-model-sagemaker-staging` workflow with `promote` selected. This moves the model to Staging, and puts it on the cluster as a [shadow](README.md#shadow-deployment)
   - Send a few payments from the UI and compare the two models (see [Web Interface](#web-interface)). This first time they give the same answers, as they are the same model
   - Run the `promote-model-sagemaker-prod` workflow with `promote` selected. It shows which model it found and its scores, so check these and approve it
   - Once approved, it runs the `deploy-model-eks-prod` workflow for you, which puts the Production model on the cluster. It then removes the shadow

<br>

## Updating Later On

| What you want to do | What to run |
|---------------------|-------------|
| **Release a new model** | These workflows in order: `run-training-pipeline`, `promote-model-sagemaker-staging`, `promote-model-sagemaker-prod`. Before the last one, compare the new model with the live one in the UI. It stops if the model has not run as a shadow |
| **Turn down a model in Staging** | The `promote-model-sagemaker-staging` workflow with `reject` selected. This also removes the shadow |
| **Go back to the previous model** | The `promote-model-sagemaker-prod` workflow with `rollback` selected. This does not change the transformer |
| **Deploy the Production model again** | The `deploy-model-eks-prod` workflow |
| **Start or remove the shadow by hand** | The `deploy-model-eks-shadow` workflow with `deploy` or `remove` selected. It needs a model in Staging to start. It always uses the same transformer as Production |
| **Deploy a new image** | The `docker-build-push-deploy-eks` workflow with "Deploy to EKS" on. If you deploy a new transformer while a shadow is running, run the `deploy-model-eks-shadow` workflow again, so the shadow uses the new one too |
| **Change anything else in the Kubernetes files** | `make deploy-eks`. This does not include `helm-values/`, which is only used by `make eks`, or the shadow's files, which are used by `make deploy-shadow-eks` |

The workflows that put something on the cluster also commit the change to GitHub for you, so run `git pull` after using any of these: `promote-model-sagemaker-staging`, `promote-model-sagemaker-prod`, `deploy-model-eks-shadow`, `deploy-model-eks-prod` and `docker-build-push-deploy-eks`.

<br>

### The Two Ways to Deploy a Model

Moving a model to Production already deploys it, so you only need these to deploy one by hand. The workflow is only for the Production model. The command uses Production too, unless you choose another stage with `MODEL_STAGE`. There is only one cluster, so it replaces the model that is running, and neither of them asks for approval.

| | `make deploy-eks` | `deploy-model-eks-prod` workflow |
|---|---|---|
| **Runs on** | Your computer | GitHub |
| **Deploys** | Everything, i.e. the model, transformer, UI, dashboard and web addresses | Only the model |
| **Use it for** | The first time, and after changing the Kubernetes files | Changing the model once everything is already running |
| **Stages** | Production, or the one you choose with `MODEL_STAGE` | Production |
| **Commits for you** | No | Yes |

The shadow has its own version of both, which are the `make deploy-shadow-eks` command and the `deploy-model-eks-shadow` workflow. They deploy the Staging model and leave the live one as it is. If you use the command, commit and push `kubernetes/eks/shadow/kustomization.yml` afterwards, as the `promote-model-sagemaker-prod` workflow reads it to check that the model has run as a shadow. To remove the shadow, use the `make remove-shadow-eks` command, or run the workflow with `remove` selected.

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

If you have already moved the model to Production, run `make kind` by itself.

To run a [shadow](README.md#shadow-deployment) as well:
```bash
cd kubernetes
make deploy-shadow-kind
```
This uses the Staging model. If you do not have one yet, add `MODEL_STAGE=Development` to try it with the Development model. To remove the shadow, run `make remove-shadow-kind`.

<br>

## Accessing the Platform

| Service | EKS | kind |
|---------|-----|------|
| **Inference UI** | `https://fraud.<your-domain>` | http://localhost:8080 |
| **Grafana** | `https://grafana.<your-domain>` | http://localhost:3000 |
| **Prometheus** | `https://prometheus.<your-domain>` | http://localhost:9090 |
| **Alertmanager** | `https://alertmanager.<your-domain>` | http://localhost:9093 |

On EKS, your browser will show a warning, as the certificate comes from the Let's Encrypt **staging** server. For a trusted certificate, switch to the production server in `kubernetes/eks/clusterissuer.yml`, then run this to replace the old one:
```bash
kubectl apply -f kubernetes/eks/clusterissuer.yml
kubectl delete secret lab-certificate -n istio-system
```

Only Grafana has a login. The UI, the model, Prometheus and Alertmanager are open to anyone with the address.

For Grafana, the username is `admin` and you can get the password with:
```bash
kubectl get secret -n monitor prom-graf-grafana -o jsonpath='{.data.admin-password}' | base64 -d
```

The dashboard is called **Fraud model**.

<br>

## How to Use the App

### Web Interface

The UI has two ways of checking a payment. Both are already filled in with an example, so you can press **Check payment** straight away:
- **All features** - The manual way. You fill in everything yourself, including the card's history, which is useful for trying things out
- **Look up card** - The automatic way. You only fill in the payment and the card number, and the rest comes from the Feature Store. This is how it would work in production, as a real payment does not come with the card's history

The answers are shown in two boxes:
- **Production model** - This is the answer that counts
- **Shadow model** - This is what the Staging model would have said, and whether the two agree. If there is no shadow, it says so

The label on each box shows if that model is **Running**, **Not ready** (it is still starting, or something is wrong) or **Not deployed**. **Unknown** means the UI could not find out.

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

The `Host` line stays the same on both clusters. It tells Istio to send the payment to the model. This goes straight to the Production model, so the shadow does not get a copy.

It returns `fraud` (true or false), `probability` (the fraud score) and `threshold` (a score above this counts as fraud).

The date has to be later than the card's last payment in the Feature Store, otherwise it gets rejected. If you have uploaded 2020 Q2 or later, use a later date than the one above.

<br>

## Testing the Model

There are two scripts for testing the live model, and both of them send it payments from the dataset. `send_payments.py` is for checking drift, and `locustfile.py` is for seeing how the model copes with a lot of payments at once. The shadow does not get a copy of these.

They use the EKS cluster by default. To use kind instead, change `MODEL_URL` at the top of the script to `http://localhost:8081/v1/models/fraud-model:predict`, and keep the port-forward from the [API](#api) section running.

<br>

### Which Files to Use

Both scripts need a quarter from `dataset/split/` that is **newer** than the ones you uploaded in step 4, but for different reasons:

- **Drift detection** (`send_payments.py`) - This sends all 13 features, so nothing is looked up and older payments still get an answer. The model has already learned from them though, so the results would look better than they really are
- **Load test** (`locustfile.py`) - This only sends the payment, so the card is looked up in the Feature Store. A payment from before the card's last one gets rejected

| Option | What it is | If you uploaded 2019 Q1 |
|--------|------------|-------------------------|
| `--input` | The quarter to send payments from | 2019 Q2 |
| `--history` | Only for drift detection. This is the quarter before `--input`, and it is used to work out what each card did in the 30 days before. None of its payments are sent | 2019 Q1 |

Do not upload the `--input` quarter to S3 (step 4) until you have finished testing with it. Uploading it adds its payments to the Feature Store, so they would no longer be new.

<br>

### Drift Detection

1. Send a week of payments to the model:
   ```bash
   cd model
   uv run python src/drift_detection/send_payments.py \
     --input ../dataset/split/fraud_dataset_2019_q2.csv \
     --history ../dataset/split/fraud_dataset_2019_q1.csv \
     --start 2019-04-01 --batch-name 2019_q2_week1
   ```
   - `--start` is the first day to send, and has to be inside the `--input` quarter
   - `--batch-name` is any new name for this week of payments, using lowercase letters, numbers and `_`. The results are saved under it

2. Run the `run-drift-detection-pipeline` workflow
   - Leave the batch name empty to check the newest one
   - The results are shown in the summary of the run

<br>

### Load Test

1. Start Locust, which picks random payments from the `--input` quarter:
   ```bash
   cd model
   uv run --with locust==2.48.0 locust -f src/load_test/locustfile.py --web-host localhost \
     --input ../dataset/split/fraud_dataset_2019_q2.csv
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
| **Did a pipeline run work?** | AWS Console → SageMaker AI → Studio → Open Studio, then Pipelines → choose the pipeline → Executions |
| **Why did a step fail?** | Click on the step in Studio → Logs. Or CloudWatch → log group `/aws/sagemaker/ProcessingJobs` (`/aws/sagemaker/TrainingJobs` for the Train step) |
| **Is the model running?** | The labels in the UI, or `kubectl get inferenceservice,pods -n model`. The live model is called `fraud-model` and the shadow is called `fraud-model-shadow` |
| **Is the shadow getting the payments?** | Grafana → **Fraud model** dashboard, with **Shadow** chosen in the dropdown |
| **Why did the shadow not start?** | `kubectl describe inferenceservice fraud-model-shadow -n model`, or the same command with `pods` instead of `inferenceservice fraud-model-shadow` |
| **Data in the offline store** | `feature-store/` in the S3 bucket |
| **Results of a drift check** | The summary of the `run-drift-detection-pipeline` workflow, or `monitoring/` in the S3 bucket |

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
   This will most likely get stuck on the VPC, as SageMaker Studio leaves things in it that Terraform does not know about. Delete these in the AWS Console, then run it again:
   - The EFS file system
   - The two security groups called `security-group-for-inbound-nfs-...` and `security-group-for-outbound-nfs-...`. They point at each other, so delete the rules inside them first

<br>

4. **Remove What Is Left**

   Terraform did not create these, so delete them if you no longer need them:
   - The `NS` record on your main domain
   - The `github-cicd-role` IAM role and the GitHub OIDC provider
   - The S3 bucket for the Terraform state
   - The `sagemaker_featurestore` database in AWS Glue, and the log groups in CloudWatch, which AWS created by itself
