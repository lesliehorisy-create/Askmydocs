from rq import Queue

from backend.redis_client import redis_client

document_queue = Queue("document", connection=redis_client)
