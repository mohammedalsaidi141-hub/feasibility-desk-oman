# Feasibility Desk - container for a public host (Hugging Face Spaces / Render).
# Build context = this repository.
FROM python:3.12-slim
WORKDIR /srv
COPY app/requirements.txt app/requirements.txt
RUN pip install --no-cache-dir -r app/requirements.txt
COPY . .
# LLM is OFF unless the host sets ANSUH_LLM=on AND an OPENAI_API_KEY secret (server-side only).
ENV HOST=0.0.0.0 PORT=7860 ANSUH_LLM=off LLM_CALLS_PER_HOUR=20 LLM_CALLS_PER_DAY=200
RUN useradd -m app && chown -R app /srv
USER app
EXPOSE 7860
CMD ["python", "app/server.py"]
