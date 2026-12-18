import os
from dotenv import load_dotenv
from google.cloud import bigquery

load_dotenv()  # doit être appelé AVANT de créer le client

print("Projet :", os.getenv("GCP_PROJECT_ID"))
print("Clé utilisée :", os.getenv("GOOGLE_APPLICATION_CREDENTIALS"))
client = bigquery.Client(project=os.getenv("GCP_PROJECT_ID"))
print("Datasets :", [d.dataset_id for d in client.list_datasets()])