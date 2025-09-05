import redis
import os
from config.settings import get_env_variable

_redis_instance = None

def get_redis_client():
    global _redis_instance
    if _redis_instance is None:
        redis_host = get_env_variable("REDIS_HOST", section="redis")
        redis_port = int(get_env_variable("REDIS_PORT", section="redis"))
        redis_db = int(get_env_variable("REDIS_DB", section="redis"))

        _redis_instance = redis.Redis(
            host=redis_host,
            port=redis_port,
            db=redis_db,
            decode_responses=True
        )
    return _redis_instance