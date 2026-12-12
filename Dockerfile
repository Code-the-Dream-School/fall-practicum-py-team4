FROM public.ecr.aws/lambda/python:3.11

# ${LAMBDA_TASK_ROOT} resolves to /var/task in AWS Lambda
WORKDIR ${LAMBDA_TASK_ROOT}

# Install system dependencies if needed
# RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*

COPY requirements-lambda.txt .

RUN pip install --no-cache-dir --upgrade pip
RUN pip install --no-cache-dir -r requirements-lambda.txt --prefer-binary

COPY . .

# include the PYTHONPATH so the modules are correctly found
# currently has two adresses (colon separated) to include contracts folder
ENV PYTHONPATH="/var/task/services/pipeline/src:/var/task/services/pipeline"

# Point AWS Lambda directly to the handler function (module.path.function_name)
CMD ["pipeline.orchestration.lambda_handler.lambda_handler"]