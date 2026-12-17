FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY docpacks/ ./docpacks/
COPY deployments/ ./deployments/
COPY data/ ./data/
COPY embedded_agent/ ./embedded_agent/

RUN python -m docpacks.build_docpacks

ENV PROFILE_PATH=deployments/aldervane/profile.yaml
EXPOSE 8101

CMD ["sh", "-c", "uvicorn embedded_agent.server:app --host 0.0.0.0 --port ${AGENT_PORT:-8101}"]
