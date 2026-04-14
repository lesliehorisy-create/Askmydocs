from rq import Connection, Worker

from backend.redis_client import redis_client


def main() -> None:
    with Connection(redis_client):
        worker = Worker(["document"])
        worker.work()


if __name__ == "__main__":
    main()
