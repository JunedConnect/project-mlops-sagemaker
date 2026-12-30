# Tests

These are the automated tests for the Python code. The top of each test file says what it checks.

They use a few made-up payments, so they do not need AWS or the cluster. To test the live model instead, see [Testing the Model](../INSTRUCTIONS.md#testing-the-model).

<br>

## When They Run

You do not have to start them. These GitHub Actions workflows run them before they build or deploy anything, and if one test fails, the workflow fails and stops there.

| Folder | What it tests | Which workflows run it |
|--------|---------------|------------------------|
| `pipelines/` | The code in the data, training and drift detection pipelines | `deploy-data-pipeline`, `deploy-training-pipeline` and `deploy-drift-detection-pipeline` |
| `transformer/` | The transformer | `docker-build-push-deploy-eks`, only when the image is `fraud-transformer` |

<br>

## Run Them Yourself

Each block starts from the main folder of the project.

**Pipelines:**
```bash
cd model
uv run --with pytest==9.2.0 pytest ../tests/pipelines
```

**Transformer:**
```bash
uv run --python 3.13 --with-requirements docker-images/transformer/requirements.txt --with pytest==9.2.0 pytest tests/transformer
```

[pytest](https://docs.pytest.org/en/stable/) is the tool that finds and runs the tests. `--with` installs it just for that run, and `--with-requirements` does the same for every package in a file. That file is the one the Docker image uses, so the transformer is tested with the same versions.

<br>

## Adding a Test

Add a function that starts with `test_` to one of these files, and say what it checks at the top. The workflows will run it with the others.
