FROM pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime

WORKDIR /service
COPY inference/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY inference/main.py .
COPY inference/manage_users.py .
COPY bicox_models /service/bicox_models

ENV BICOX_MODEL_ROOT=/models
ENV BICOX_DEVICE=auto
ENV PORT=8001
EXPOSE 8001
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8001}"]
