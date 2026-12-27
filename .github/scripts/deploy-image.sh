#!/bin/bash
set -e

NAME=$1
TAG=$2
IMAGE=677276074604.dkr.ecr.eu-west-2.amazonaws.com/$NAME:$TAG

if [ "$NAME" = "inference-ui" ]; then
  kubectl set image deployment/inference-ui inference-ui=$IMAGE -n inference-ui
elif [ "$NAME" = "fraud-transformer" ]; then
  kubectl patch inferenceservice fraud-model -n model --type json \
    --patch '[{"op": "replace", "path": "/spec/transformer/containers/0/image", "value": "'$IMAGE'"}]'
elif [ "$NAME" = "sklearnserver-1-9" ]; then
  kubectl patch clusterservingruntime kserve-sklearnserver --type json \
    --patch '[{"op": "replace", "path": "/spec/containers/0/image", "value": "'$IMAGE'"}]'
fi
