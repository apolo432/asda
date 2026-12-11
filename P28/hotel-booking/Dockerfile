# One image for the three Python processes of the stack: the booking API (main.py), the notification
# service and the reporting service. docker-compose.yml picks the command.
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOTEL_LISTEN=0.0.0.0
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 5080 5081
CMD ["python", "main.py"]
