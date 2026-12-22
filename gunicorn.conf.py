# Réglages Gunicorn pour LineUp.
# Deux processus, plusieurs fils : les pages et les photos sont servies en
# parallèle au lieu d'attendre l'une après l'autre sur la machine gratuite.
workers = 2
threads = 8
timeout = 60
max_requests = 2000
max_requests_jitter = 200
