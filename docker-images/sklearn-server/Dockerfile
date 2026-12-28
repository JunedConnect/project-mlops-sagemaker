# KServe's sklearn model server with scikit-learn upgraded to the version the model was trained with (1.9.0). This is because the published image (kserve/sklearnserver:v0.22.0-rc1) has 1.5.x which is not compatible.
# Source code for the image (kserve/sklearnserver:v0.22.0-rc1): https://github.com/kserve/kserve/tree/v0.22.0-rc1/python/sklearnserver
# image being used is kserve/sklearnserver:v0.22.0-rc1
FROM kserve/sklearnserver@sha256:0b250470e7f854267a03fdf9be7169d70040e51179b5517eb5467c9ac4482104

RUN pip --python /prod_venv/bin/python install --no-cache-dir scikit-learn==1.9.0
