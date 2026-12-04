FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Un utilisateur non privilégié : le consommateur n'a aucune raison d'être root.
RUN useradd --create-home --uid 10001 lac && chown -R lac /app
USER lac
CMD ["python", "-u", "stream_vers_lac.py"]
