# JobOrchestrator Lambda container image. The AWS base image brings the runtime interface client,
# the emulator for local runs and boto3.
# Build from the repository root (the image also needs syncCommon/):
#   docker build --platform linux/amd64 --provenance=false -f jobOrchestrator/Dockerfile -t toaletka-job-orchestrator .
FROM public.ecr.aws/lambda/python:3.12

COPY jobOrchestrator/requirements-lambda.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements-lambda.txt

COPY syncCommon/sync_common/ ${LAMBDA_TASK_ROOT}/sync_common/
COPY jobOrchestrator/src/ ${LAMBDA_TASK_ROOT}/

CMD ["handler.lambda_handler"]
