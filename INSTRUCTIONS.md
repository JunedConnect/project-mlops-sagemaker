# Instructions

How to set up, use and remove the project. For what it is and how it works, see the [README](README.md).

- [Prerequisites](#prerequisites)
- [Configuration](#configuration)
- [Deployment Steps](#deployment-steps)
- [Updating Later On](#updating-later-on)
- [Running it Locally](#running-it-locally)
- [Accessing the Platform](#accessing-the-platform)
- [How to Use the App](#how-to-use-the-app)
- [Where to Check Things](#where-to-check-things)
- [Cleanup](#cleanup)

<br>

## Prerequisites

- Terraform (>= 1.11.0)
- AWS CLI configured with credentials
- kubectl
- Helm
- uv
- jq
- A domain which you can add DNS records to
- An S3 bucket for the Terraform state
- Docker and kind (only for running it locally)

<br>

### GitHub Actions IAM Role (manual, one-time)

The workflows authenticate to AWS using OIDC, so no static credentials are needed. You need to create this role manually in AWS:
- Add GitHub as an OIDC identity provider in IAM (`https://token.actions.githubusercontent.com`)
- Create an IAM role that trusts that provider, scoped to your repository (e.g. `repo:your-org/your-repo:*`)
- Attach the permissions the workflows need (SageMaker, S3, ECR push, `eks:DescribeCluster` and `iam:PassRole` for the SageMaker role)

<br>

### Dataset

The data isn't stored in this repo. It's the [Credit Card Transactions Fraud Detection Dataset](https://www.kaggle.com/datasets/kartik2112/fraud-detection) from Kaggle, which has around 1.85 million simulated payments from 2019 and 2020. Join the two files together and split them into quarters, e.g. `dataset/split/fraud_dataset_2019_q1.csv`.

<br>

## Configuration

Before deploying, update these configuration values:

**Terraform Configuration** (`terraform/terraform.tfvars`):
- `domain_name` - domain for the Route53 hosted zone
- `admin_user_arn` - your IAM user, which gets admin access to the cluster
- `github_role_arn` - the GitHub Actions IAM role from above
- `studio_user_profile_name` - name of your SageMaker Studio profile
- `aws_tags` - resource tags. `Project` and `Environment` are also used to name everything, so if you change them, change the names in the files below too

**Terraform State** (`terraform/provider.tf`):
- `bucket` - your S3 bucket for the Terraform state

**GitHub Actions** (`.github/`):
- `role-to-assume` - the GitHub Actions IAM role, in each workflow
- AWS account ID - in `docker-build-push-deploy-eks.yml`, `promote-model-sagemaker-staging.yml`, `promote-model-sagemaker-prod.yml`, `deploy-model-eks.yml` and `run-drift-detection-pipeline.yml`

**SageMaker Pipelines** (`model/pipeline/`):
- `ROLE_ARN`, `BUCKET` and the S3 folders - at the top of each file

**Kubernetes** (`kubernetes/eks/`):
- Domain name - in `istio.yml`, `certificate.yml`, `clusterissuer.yml` and `helm-values/external-dns-values.yml`
- Email address - in `clusterissuer.yml` (for Let's Encrypt)
- ECR address - in `kustomization.yml` and `helm-values/kserve-values.yml`

**Testing Scripts** (`model/src/`):
- `MODEL_URL` - in `drift_detection/send_payments.py` and `load_test/locustfile.py`
- `BUCKET` - in `drift_detection/send_payments.py`

<br>

## Deployment Steps

**Important**: Follow this order, as each step needs the one before it.

1. **Deploy Infrastructure**
   ```bash
   cd terraform && terraform init && terraform apply
   ```
   This creates the VPC, EKS cluster, S3 bucket, ECR repositories, Lambda, Route53 hosted zone and everything in SageMaker. The pipelines are only placeholders at this point.

   Afterwards, copy the nameservers from the new Route53 hosted zone and add them as NS records with your domain provider.

<br>

2. **Deploy the Pipelines**
   - Go to GitHub Actions and run each of these:
     - `deploy-data-pipeline`
     - `deploy-training-pipeline`
     - `deploy-drift-detection-pipeline`
   - After this, they deploy automatically whenever their code changes on the `dev` branch

<br>

3. **Upload the Data**
   ```bash
   aws s3 cp dataset/split/fraud_dataset_2019_q1.csv s3://<bucket-name>/dataset/raw/
   ```
   This starts the data pipeline, which you can follow in SageMaker Studio.

   **Note**: Upload the files in date order. Once a run finishes, wait around 15 minutes before uploading the next one, as this is how long the offline store takes to update.

<br>

4. **Train the Model**
   - Wait around 15 minutes after the last data pipeline run
   - Go to GitHub Actions → run-training-pipeline → Run workflow
   - The result is shown in the summary of the run

<br>

5. **Move the Model to Production**
   - In the GitHub repository settings, create an environment called `production` and add yourself as a required reviewer. Without this, `promote-model-sagemaker-prod` won't wait for approval
   - Go to GitHub Actions → promote-model-sagemaker-staging → Run workflow, with `promote` selected
   - Do the same with promote-model-sagemaker-prod. It shows which model it found, so check this and approve it
   - The deploy part will fail this first time, as there is no cluster yet

<br>

6. **Build and Push Docker Images**
   - Go to GitHub Actions → docker-build-push-deploy-eks → Run workflow
     - Run it once for each image, i.e. `inference-ui`, `fraud-transformer` and `sklearnserver-1-9`
     - Leave "Deploy to EKS" off, as there is nothing on the cluster to update yet
   - Put the image tag (the commit SHA) in `kubernetes/eks/kustomization.yml` and `kubernetes/eks/helm-values/kserve-values.yml`

<br>

7. **Set up the Cluster**
   ```bash
   cd kubernetes
   make eks
   ```
   This installs Cert-Manager, Istio, Knative, External-DNS, KServe, Prometheus and Grafana.

<br>

8. **Deploy Everything**
   ```bash
   make deploy-eks
   ```
   This finds the Production model, and deploys it along with the transformer, the UI and the dashboard.

<br>

## Updating Later On

- **New model** - Run `promote-model-sagemaker-staging`, then `promote-model-sagemaker-prod`
- **New image** - Run `docker-build-push-deploy-eks` with "Deploy to EKS" on
- **Anything else in `kubernetes/eks/`** - Run `make deploy-eks`

`deploy-model-eks` can also be run by itself. There is only one cluster, so choosing Development replaces the model that is running.

`deploy-model-eks` and `docker-build-push-deploy-eks` commit the change for you, so run `git pull` before using `make deploy-eks`.

<br>

## Running it Locally

You can run the same model on a kind cluster instead of EKS. You still need steps 1 to 5 from [Deployment Steps](#deployment-steps), as the model and the Feature Store are in AWS.

1. In the AWS Console, create an access key for the `mlops-sagemaker-dev-kind` IAM user. Terraform creates this user with only the access that kind needs

2. Add the key to `kubernetes/.env` (this is ignored by Git):
   ```bash
   AWS_ACCESS_KEY_ID=your-access-key
   AWS_SECRET_ACCESS_KEY=your-secret-key
   AWS_DEFAULT_REGION=eu-west-2
   ```

3. Create the cluster and deploy everything:
   ```bash
   cd kubernetes
   make kind
   ```

Both clusters use the Production model. To use the one in Development, change `MODEL_STAGE` at the top of the Makefile.

<br>

## Accessing the Platform

| Service | EKS | kind |
|---------|-----|------|
| **Inference UI** | `https://fraud.<your-domain>` | http://localhost:8080 |
| **Grafana** | `https://grafana.<your-domain>` | http://localhost:3000 |
| **Prometheus** | `https://prometheus.<your-domain>` | http://localhost:9090 |
| **Alertmanager** | `https://alertmanager.<your-domain>` | http://localhost:9093 |

Your browser will show a warning on EKS, as the certificate comes from the Let's Encrypt **staging** server. For a trusted certificate, switch to the production server in `kubernetes/eks/clusterissuer.yml`.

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

You can also send a payment straight to the model. The address depends on where it is running:

| Cluster | Address |
|---------|---------|
| **EKS** | `http://fraud.<your-domain>` |
| **kind** | `http://localhost:8081` |

For kind, open a way in to the model first and keep it running:

```bash
kubectl port-forward -n istio-system svc/istio-ingressgateway 8081:80
```

Then send the payment:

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

It returns `fraud` (true or false), `probability` (the fraud score) and `threshold` (a score above this counts as fraud).

The date has to be later than the card's last payment in the Feature Store, otherwise it gets rejected. If you have uploaded data past June 2020, use a later date than the one above.

<br>

### Choosing the Right Quarter

**Important**: The drift check and the load test both need payments from **after** the last quarter you uploaded to the Feature Store. The model has already learned from the earlier ones, so the drift results would look better than they really are, and the load test payments would get rejected for being too old.

| Last quarter uploaded | Quarter to send (`--input`) | Quarter before it (`--history`) |
|-----------------------|-----------------------------|---------------------------------|
| 2019 Q1 | 2019 Q2 | 2019 Q1 |
| **2019 Q2** (used in the examples below) | **2019 Q3** | **2019 Q2** |
| 2019 Q3 | 2019 Q4 | 2019 Q3 |

`--history` is only needed for the drift check. It is used to work out what each card did in the 30 days before, and none of its payments are sent.

Don't upload the quarter you are sending to `dataset/raw/` until you have finished testing with it.

<br>

### Check for Drift

1. Send a week of payments to the model:
   ```bash
   cd model
   uv run python src/drift_detection/send_payments.py \
     --input ../dataset/split/fraud_dataset_2019_q3.csv \
     --history ../dataset/split/fraud_dataset_2019_q2.csv \
     --start 2019-07-01 --batch-name 2019_q3_week1
   ```

2. Go to GitHub Actions → run-drift-detection-pipeline → Run workflow
   - Leave the batch name empty to check the newest one
   - The results are shown in the summary of the run

<br>

### Load Test

This picks random payments from the quarter in `--input`:

```bash
cd model
uv run --with locust==2.48.0 locust -f src/load_test/locustfile.py --web-host localhost \
  --input ../dataset/split/fraud_dataset_2019_q3.csv
```

Then open http://localhost:8089 and choose the number of users. Each user sends one payment a second.

For both of these on kind, change `MODEL_URL` at the top of the script to `http://localhost:8081/v1/models/fraud-model:predict` and keep the port-forward from above running.

You can see how the model is coping in the **Fraud model** dashboard in Grafana.

<br>

## Where to Check Things

If something doesn't look right, these are the places to look:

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

Remove everything from the cluster first, otherwise the load balancer and DNS records get left behind:

```bash
cd kubernetes && make destroy-eks
cd ../terraform && terraform destroy
```

A few things have to be deleted by hand, otherwise `terraform destroy` will fail:
- Everything inside the S3 bucket (including old versions of the files) and the ECR repositories
- The access key for the kind IAM user, if you made one
- The EFS file system and two security groups (`security-group-for-inbound-nfs-...` and `security-group-for-outbound-nfs-...`). SageMaker Studio creates these itself, so Terraform doesn't know about them and they stop the VPC from being deleted

For the local cluster:
```bash
cd kubernetes && make delete-kind
```
