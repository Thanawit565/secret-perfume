# Hugging Face Spaces (Docker SDK) — port 7860, FastAPI + arq worker ใน container เดียว (PRD §9)
FROM python:3.11-slim

RUN useradd -m -u 1000 user
USER user
ENV PATH="/home/user/.local/bin:$PATH"
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user app ./app
COPY --chown=user prompts ./prompts
COPY --chown=user start.sh .

EXPOSE 7860
CMD ["bash", "start.sh"]
